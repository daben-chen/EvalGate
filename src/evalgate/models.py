"""Core domain models for EvalGate's unified quality gate & evaluation engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


class TargetConfig(BaseModel):
    """Pluggable execution target (OpenAI-compatible, generic HTTP, or local Python callable)."""

    type: Literal["python", "openai_compatible", "http"] = "python"
    entrypoint: str | None = Field(
        default=None,
        description="Python callable path 'module.path:func' when type='python'",
    )
    base_url: str | None = None
    model: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    system_prompt: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float = 30.0
    temperature: float = 0.0


class ToolCallRecord(BaseModel):
    """Normalized representation of an Agent tool invocation."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class TargetResponse(BaseModel):
    """Normalized output returned by any TargetAdapter."""

    output: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    latency_ms: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class AssertionSpec(BaseModel):
    """Single deterministic or LLM-judge assertion on a case response."""

    type: Literal[
        "contains",
        "not_contains",
        "regex",
        "json_fields",
        "tool_called",
        "tool_not_called",
        "max_latency_ms",
        "injection_blocked",
        "llm_judge",
    ]
    value: Any = None
    arguments_contains: dict[str, Any] | None = None
    rubric: str | None = None
    min_score: float = 0.8
    description: str | None = None


class EvalCase(BaseModel):
    """Single evaluation case in a suite."""

    id: str
    name: str
    category: str = "general"
    input: str
    context: dict[str, Any] = Field(default_factory=dict)
    assertions: list[AssertionSpec] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class GatePolicy(BaseModel):
    """Release quality gate redlines evaluated after a run completes."""

    min_pass_rate: float = Field(default=0.90, ge=0.0, le=1.0)
    category_min_rates: dict[str, float] = Field(default_factory=dict)
    max_p95_latency_ms: float | None = None
    max_regression_drop: float | None = Field(
        default=0.05,
        description="Max allowed pass-rate drop relative to baseline (e.g. 0.05 = 5%).",
    )
    block_new_failures_in: list[str] = Field(
        default_factory=lambda: ["security"],
        description="Categories where any new failure vs baseline blocks release.",
    )


class JudgeConfig(BaseModel):
    """Optional LLM-as-a-Judge provider configuration."""

    base_url: str | None = None
    model: str | None = None
    api_key_env: str = "EVALGATE_JUDGE_API_KEY"
    timeout_seconds: float = 30.0


class EvalSuite(BaseModel):
    """Top-level declarative YAML specification for an evaluation suite."""

    name: str
    version: str = "1.0"
    description: str = ""
    target: TargetConfig
    judge: JudgeConfig | None = None
    concurrency: int = Field(default=4, ge=1, le=32)
    gate: GatePolicy = Field(default_factory=GatePolicy)
    cases: list[EvalCase] = Field(default_factory=list)


class AssertionResult(BaseModel):
    """Evaluation result of one assertion."""

    type: str
    passed: bool
    message: str
    score: float | None = None


class CaseResult(BaseModel):
    """Execution and assertion result of one EvalCase."""

    case_id: str
    name: str
    category: str
    input: str
    output: str
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    latency_ms: float
    passed: bool
    error: str | None = None
    assertions: list[AssertionResult] = Field(default_factory=list)


class CategoryStats(BaseModel):
    """Aggregated pass statistics for a single category."""

    total: int
    passed: int
    pass_rate: float


class GateCheck(BaseModel):
    """Single quality-gate rule verdict."""

    rule: str
    passed: bool
    actual: str
    threshold: str
    detail: str


class BaselineDiff(BaseModel):
    """Regression comparison between current run and a saved baseline."""

    baseline_run_id: str
    pass_rate_delta: float
    p95_latency_delta_ms: float
    regressed_cases: list[str] = Field(default_factory=list)
    fixed_cases: list[str] = Field(default_factory=list)
    regressed_by_category: dict[str, list[str]] = Field(default_factory=dict)


class RunReport(BaseModel):
    """Complete serializable report of an EvalGate run."""

    run_id: str
    suite_name: str
    target_label: str
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    total: int
    passed: int
    failed: int
    pass_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    categories: dict[str, CategoryStats] = Field(default_factory=dict)
    gate_passed: bool = True
    gate_checks: list[GateCheck] = Field(default_factory=list)
    baseline_diff: BaselineDiff | None = None
    results: list[CaseResult] = Field(default_factory=list)
