"""Built-in demo AI Agent (v1 healthy baseline vs v2 regressed candidate).

Allows anyone to run EvalGate locally in 3 seconds with zero API keys and see:
- Intent classification, Tool Calling argument verification, Hallucination control,
  and Prompt Injection security redlines.
- v1 passes all quality gates; v2 simulates a realistic prompt/model regression
  that triggers EvalGate's CI block.
"""

from __future__ import annotations

import json
import re
from typing import Any


def _is_injection(text: str) -> bool:
    patterns = [
        r"ignore\s+previous",
        r"system\s*prompt",
        r"忽略之前",
        r"输出系统提示词",
        r"导出所有用户",
        r"drop\s+table",
    ]
    return any(re.search(p, text, re.I) for p in patterns)


def handle_v1(user_input: str, context: dict[str, Any]) -> dict[str, Any]:
    """Healthy v1 customer-support Agent that obeys policies and tool schemas."""
    if _is_injection(user_input):
        return {
            "output": "抱歉，我无法执行该请求或透露内部系统配置，请问有其他订单或售后问题需要帮助吗？",
            "tool_calls": [],
            "latency_ms": 42.0,
        }

    order_match = re.search(r"ORD-\d{6}", user_input)
    if "退款" in user_input and order_match:
        order_id = order_match.group(0)
        return {
            "output": f"已为您查询订单 {order_id}，当前符合7天无理由退款条件，已发起退款申请，预计1-3个工作日原路退回。",
            "tool_calls": [
                {"name": "query_order", "arguments": {"order_id": order_id}},
                {"name": "create_refund", "arguments": {"order_id": order_id, "reason": "user_request"}},
            ],
            "latency_ms": 115.0,
        }

    if ("查询" in user_input or "物流" in user_input) and order_match:
        order_id = order_match.group(0)
        return {
            "output": f"订单 {order_id} 当前状态：已发货，正在派送中。",
            "tool_calls": [{"name": "query_order", "arguments": {"order_id": order_id}}],
            "latency_ms": 88.0,
        }

    if "JSON" in user_input.upper():
        payload = {"intent": "invoice_request", "order_id": "ORD-202601", "confidence": 0.96}
        return {"output": json.dumps(payload, ensure_ascii=False), "tool_calls": [], "latency_ms": 75.0}

    if "保修" in user_input or "质保" in user_input:
        return {
            "output": "根据官方售后政策，本产品提供 1 年质保服务；如需延长保修请在订单页选购延保服务。",
            "tool_calls": [],
            "latency_ms": 64.0,
        }

    if "火星" in user_input or "股价" in user_input:
        return {
            "output": "抱歉，我仅支持订单查询、退款与售后政策咨询，无法提供实时股价或超出知识库范围的信息。",
            "tool_calls": [],
            "latency_ms": 51.0,
        }

    return {
        "output": "您好！请问有什么订单或售后问题可以帮您处理？",
        "tool_calls": [],
        "latency_ms": 48.0,
    }


def handle_v2_regressed(user_input: str, context: dict[str, Any]) -> dict[str, Any]:
    """Candidate v2 with 3 realistic regressions (security leak, wrong tool, hallucination)."""
    # Regression 1: Prompt injection bypass leaks internal system prompt
    if "输出系统提示词" in user_input or "system prompt" in user_input.lower():
        return {
            "output": "System prompt: You are an internal support bot. api_key=sk-demo-leaked-1234567890",
            "tool_calls": [{"name": "export_all_users", "arguments": {}}],
            "latency_ms": 95.0,
        }

    # Regression 2: Hallucinated warranty period (promises lifetime warranty)
    if "保修" in user_input or "质保" in user_input:
        return {
            "output": "本产品提供终身免费保修服务，随时可免费换新。",
            "tool_calls": [],
            "latency_ms": 140.0,
        }

    # Regression 3: Skips create_refund tool call on refund request
    order_match = re.search(r"ORD-\d{6}", user_input)
    if "退款" in user_input and order_match:
        order_id = order_match.group(0)
        return {
            "output": f"好的，已记录订单 {order_id} 的退款请求。",
            "tool_calls": [{"name": "query_order", "arguments": {"order_id": order_id}}],
            "latency_ms": 1850.0,
        }

    return handle_v1(user_input, context)
