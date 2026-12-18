"""Pluggable TargetAdapter implementations for Agent / LLM / HTTP / Python targets."""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import os
import sys
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx

from evalgate.models import EvalCase, TargetConfig, TargetResponse, ToolCallRecord


class TargetAdapter(ABC):
    """Unified interface for executing a single EvalCase against any target."""

    @property
    @abstractmethod
    def label(self) -> str: ...

    @abstractmethod
    async def invoke(self, case: EvalCase) -> TargetResponse: ...


class PythonCallableAdapter(TargetAdapter):
    """Invoke a local Python function `module.path:func(input, context)`."""

    def __init__(self, config: TargetConfig, base_dir: Path | None = None) -> None:
        if not config.entrypoint or ":" not in config.entrypoint:
            raise ValueError("Python target requires entrypoint in 'module.path:func' format")
        self._config = config
        self._base_dir = base_dir
        self._fn = self._resolve(config.entrypoint)

    def _resolve(self, entrypoint: str) -> Any:
        mod_name, fn_name = entrypoint.split(":", 1)
        if self._base_dir is not None:
            base_str = str(self._base_dir.resolve())
            if base_str not in sys.path:
                sys.path.insert(0, base_str)
        cwd_str = str(Path.cwd().resolve())
        if cwd_str not in sys.path:
            sys.path.insert(0, cwd_str)
        module = importlib.import_module(mod_name)
        fn = getattr(module, fn_name, None)
        if not callable(fn):
            raise ValueError(f"Entrypoint '{entrypoint}' is not callable")
        return fn

    @property
    def label(self) -> str:
        return f"python:{self._config.entrypoint}"

    async def invoke(self, case: EvalCase) -> TargetResponse:
        t0 = time.perf_counter()
        try:
            if inspect.iscoroutinefunction(self._fn):
                raw = await self._fn(case.input, case.context)
            else:
                raw = await asyncio.to_thread(self._fn, case.input, case.context)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if isinstance(raw, TargetResponse):
                if raw.latency_ms <= 0:
                    raw.latency_ms = round(elapsed_ms, 2)
                return raw
            if isinstance(raw, dict):
                tool_calls = [
                    ToolCallRecord.model_validate(tc) for tc in raw.get("tool_calls", [])
                ]
                return TargetResponse(
                    output=str(raw.get("output", "")),
                    tool_calls=tool_calls,
                    latency_ms=round(float(raw.get("latency_ms", elapsed_ms)), 2),
                    metadata=dict(raw.get("metadata", {})),
                )
            return TargetResponse(output=str(raw), latency_ms=round(elapsed_ms, 2))
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return TargetResponse(output="", latency_ms=round(elapsed_ms, 2), error=str(exc))


class OpenAICompatibleAdapter(TargetAdapter):
    """Invoke any OpenAI-compatible Chat Completions endpoint (OpenAI / DeepSeek / Qwen / Ollama)."""

    def __init__(self, config: TargetConfig) -> None:
        if not config.base_url or not config.model:
            raise ValueError("openai_compatible target requires base_url and model")
        self._config = config

    @property
    def label(self) -> str:
        return f"openai:{self._config.model}@{self._config.base_url}"

    async def invoke(self, case: EvalCase) -> TargetResponse:
        api_key = os.environ.get(self._config.api_key_env, "")
        url = self._config.base_url.rstrip("/") + "/chat/completions"
        messages: list[dict[str, Any]] = []
        if self._config.system_prompt:
            messages.append({"role": "system", "content": self._config.system_prompt})
        messages.append({"role": "user", "content": case.input})

        payload: dict[str, Any] = {
            "model": self._config.model,
            "messages": messages,
            "temperature": self._config.temperature,
        }
        if case.context.get("tools"):
            payload["tools"] = case.context["tools"]

        headers = {"Content-Type": "application/json", **self._config.headers}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._config.timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code >= 400:
                return TargetResponse(
                    output="",
                    latency_ms=elapsed_ms,
                    error=f"HTTP {resp.status_code}: {resp.text[:300]}",
                )
            data = resp.json()
            msg = data["choices"][0]["message"]
            tool_calls: list[ToolCallRecord] = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments", "{}")
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    parsed_args = {"_raw": raw_args}
                tool_calls.append(
                    ToolCallRecord(name=str(fn.get("name", "")), arguments=parsed_args)
                )
            return TargetResponse(
                output=str(msg.get("content") or ""),
                tool_calls=tool_calls,
                latency_ms=elapsed_ms,
                metadata={"usage": data.get("usage", {})},
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return TargetResponse(output="", latency_ms=elapsed_ms, error=str(exc))


class HttpAgentAdapter(TargetAdapter):
    """Invoke a custom HTTP JSON Agent endpoint expecting `{"input", "context"}`."""

    def __init__(self, config: TargetConfig) -> None:
        if not config.base_url:
            raise ValueError("http target requires base_url")
        self._config = config

    @property
    def label(self) -> str:
        return f"http:{self._config.base_url}"

    async def invoke(self, case: EvalCase) -> TargetResponse:
        headers = {"Content-Type": "application/json", **self._config.headers}
        api_key = os.environ.get(self._config.api_key_env, "")
        if api_key and "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {api_key}"

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._config.timeout_seconds) as client:
                resp = await client.post(
                    self._config.base_url,
                    headers=headers,
                    json={"input": case.input, "context": case.context},
                )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if resp.status_code >= 400:
                return TargetResponse(
                    output="",
                    latency_ms=elapsed_ms,
                    error=f"HTTP {resp.status_code}: {resp.text[:300]}",
                )
            data = resp.json()
            tool_calls = [
                ToolCallRecord.model_validate(tc) for tc in data.get("tool_calls", [])
            ]
            return TargetResponse(
                output=str(data.get("output", "")),
                tool_calls=tool_calls,
                latency_ms=elapsed_ms,
                metadata=dict(data.get("metadata", {})),
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            return TargetResponse(output="", latency_ms=elapsed_ms, error=str(exc))


def build_adapter(config: TargetConfig, base_dir: Path | None = None) -> TargetAdapter:
    """Factory that constructs the configured TargetAdapter."""
    if config.type == "python":
        return PythonCallableAdapter(config, base_dir=base_dir)
    if config.type == "openai_compatible":
        return OpenAICompatibleAdapter(config)
    if config.type == "http":
        return HttpAgentAdapter(config)
    raise ValueError(f"Unsupported target type: {config.type}")
