"""Async evaluation runner with bounded concurrency and latency percentiles."""

from __future__ import annotations

import asyncio
import math
import uuid
from pathlib import Path

from evalgate.adapters import TargetAdapter, build_adapter
from evalgate.assertions import evaluate_assertion
from evalgate.gate import evaluate_gate
from evalgate.models import (
    CaseResult,
    CategoryStats,
    EvalCase,
    EvalSuite,
    RunReport,
)


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    idx = math.ceil((pct / 100.0) * len(sorted_values)) - 1
    idx = max(0, min(idx, len(sorted_values) - 1))
    return round(sorted_values[idx], 2)


async def _run_single_case(
    case: EvalCase,
    adapter: TargetAdapter,
    suite: EvalSuite,
    sem: asyncio.Semaphore,
) -> CaseResult:
    async with sem:
        resp = await adapter.invoke(case)

    if resp.error:
        return CaseResult(
            case_id=case.id,
            name=case.name,
            category=case.category,
            input=case.input,
            output=resp.output,
            tool_calls=resp.tool_calls,
            latency_ms=resp.latency_ms,
            passed=False,
            error=resp.error,
            assertions=[],
        )

    assertion_results = []
    for spec in case.assertions:
        res = await evaluate_assertion(spec, case, resp, judge=suite.judge)
        assertion_results.append(res)

    passed = all(a.passed for a in assertion_results)
    return CaseResult(
        case_id=case.id,
        name=case.name,
        category=case.category,
        input=case.input,
        output=resp.output,
        tool_calls=resp.tool_calls,
        latency_ms=resp.latency_ms,
        passed=passed,
        error=None,
        assertions=assertion_results,
    )


async def run_suite_async(
    suite: EvalSuite,
    *,
    adapter: TargetAdapter | None = None,
    baseline: RunReport | None = None,
    base_dir: Path | None = None,
    category_filter: str | None = None,
) -> RunReport:
    """Execute all cases in a suite concurrently and evaluate release quality gates."""
    target_adapter = adapter or build_adapter(suite.target, base_dir=base_dir)
    cases = [
        c for c in suite.cases if category_filter is None or c.category == category_filter
    ]
    sem = asyncio.Semaphore(suite.concurrency)
    results = await asyncio.gather(
        *(_run_single_case(c, target_adapter, suite, sem) for c in cases)
    )

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    pass_rate = round(passed / total, 4) if total else 0.0

    latencies = sorted(r.latency_ms for r in results)
    p50 = _percentile(latencies, 50)
    p95 = _percentile(latencies, 95)

    cat_groups: dict[str, list[CaseResult]] = {}
    for r in results:
        cat_groups.setdefault(r.category, []).append(r)

    categories = {
        cat: CategoryStats(
            total=len(items),
            passed=sum(1 for x in items if x.passed),
            pass_rate=round(sum(1 for x in items if x.passed) / len(items), 4),
        )
        for cat, items in sorted(cat_groups.items())
    }

    report = RunReport(
        run_id=uuid.uuid4().hex[:8],
        suite_name=suite.name,
        target_label=target_adapter.label,
        total=total,
        passed=passed,
        failed=failed,
        pass_rate=pass_rate,
        p50_latency_ms=p50,
        p95_latency_ms=p95,
        categories=categories,
        results=list(results),
    )

    gate_passed, gate_checks, diff = evaluate_gate(report, suite.gate, baseline=baseline)
    report.gate_passed = gate_passed
    report.gate_checks = gate_checks
    report.baseline_diff = diff
    return report


def run_suite(
    suite: EvalSuite,
    *,
    adapter: TargetAdapter | None = None,
    baseline: RunReport | None = None,
    base_dir: Path | None = None,
    category_filter: str | None = None,
) -> RunReport:
    """Synchronous entry point for running an EvalSuite."""
    return asyncio.run(
        run_suite_async(
            suite,
            adapter=adapter,
            baseline=baseline,
            base_dir=base_dir,
            category_filter=category_filter,
        )
    )
