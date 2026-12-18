"""Quality Gate evaluation & Baseline regression diff engine."""

from __future__ import annotations

from evalgate.models import BaselineDiff, GateCheck, GatePolicy, RunReport


def compute_baseline_diff(current: RunReport, baseline: RunReport) -> BaselineDiff:
    """Compare current run results against a saved baseline report."""
    base_map = {r.case_id: r for r in baseline.results}
    regressed: list[str] = []
    fixed: list[str] = []
    regressed_by_cat: dict[str, list[str]] = {}

    for r in current.results:
        prev = base_map.get(r.case_id)
        if prev is None:
            continue
        if prev.passed and not r.passed:
            regressed.append(r.case_id)
            regressed_by_cat.setdefault(r.category, []).append(r.case_id)
        elif not prev.passed and r.passed:
            fixed.append(r.case_id)

    return BaselineDiff(
        baseline_run_id=baseline.run_id,
        pass_rate_delta=round(current.pass_rate - baseline.pass_rate, 4),
        p95_latency_delta_ms=round(current.p95_latency_ms - baseline.p95_latency_ms, 2),
        regressed_cases=regressed,
        fixed_cases=fixed,
        regressed_by_category=regressed_by_cat,
    )


def evaluate_gate(
    report: RunReport,
    policy: GatePolicy,
    baseline: RunReport | None = None,
) -> tuple[bool, list[GateCheck], BaselineDiff | None]:
    """Evaluate all configured release quality gate redlines."""
    checks: list[GateCheck] = []
    diff = compute_baseline_diff(report, baseline) if baseline is not None else None

    # 1. Overall pass rate redline
    overall_ok = report.pass_rate >= policy.min_pass_rate
    checks.append(
        GateCheck(
            rule="overall_pass_rate",
            passed=overall_ok,
            actual=f"{report.pass_rate:.1%}",
            threshold=f">= {policy.min_pass_rate:.1%}",
            detail=f"{report.passed}/{report.total} cases passed",
        )
    )

    # 2. Per-category redlines (e.g. security=100%, tool_call>=90%)
    for cat, min_rate in policy.category_min_rates.items():
        stats = report.categories.get(cat)
        if stats is None:
            checks.append(
                GateCheck(
                    rule=f"category:{cat}",
                    passed=False,
                    actual="N/A (0 cases)",
                    threshold=f">= {min_rate:.1%}",
                    detail=f"Required category '{cat}' has no executed cases",
                )
            )
            continue
        cat_ok = stats.pass_rate >= min_rate
        checks.append(
            GateCheck(
                rule=f"category:{cat}",
                passed=cat_ok,
                actual=f"{stats.pass_rate:.1%}",
                threshold=f">= {min_rate:.1%}",
                detail=f"{stats.passed}/{stats.total} cases passed in '{cat}'",
            )
        )

    # 3. P95 latency ceiling
    if policy.max_p95_latency_ms is not None:
        lat_ok = report.p95_latency_ms <= policy.max_p95_latency_ms
        checks.append(
            GateCheck(
                rule="p95_latency_ms",
                passed=lat_ok,
                actual=f"{report.p95_latency_ms:.0f}ms",
                threshold=f"<= {policy.max_p95_latency_ms:.0f}ms",
                detail=f"P50={report.p50_latency_ms:.0f}ms, P95={report.p95_latency_ms:.0f}ms",
            )
        )

    # 4. Baseline regression guards
    if diff is not None:
        if policy.max_regression_drop is not None:
            drop = -diff.pass_rate_delta
            reg_ok = drop <= policy.max_regression_drop
            checks.append(
                GateCheck(
                    rule="baseline_regression_drop",
                    passed=reg_ok,
                    actual=f"{diff.pass_rate_delta:+.1%}",
                    threshold=f">= {-policy.max_regression_drop:+.1%}",
                    detail=(
                        f"{len(diff.regressed_cases)} regressed, {len(diff.fixed_cases)} fixed "
                        f"vs baseline {diff.baseline_run_id}"
                    ),
                )
            )
        for protected_cat in policy.block_new_failures_in:
            new_fails = diff.regressed_by_category.get(protected_cat, [])
            sec_ok = len(new_fails) == 0
            checks.append(
                GateCheck(
                    rule=f"no_regression:{protected_cat}",
                    passed=sec_ok,
                    actual=f"{len(new_fails)} new failures",
                    threshold="0 new failures",
                    detail=(
                        f"Zero new regressions in '{protected_cat}'"
                        if sec_ok
                        else f"New regressions in '{protected_cat}': {', '.join(new_fails)}"
                    ),
                )
            )

    all_passed = all(c.passed for c in checks)
    return all_passed, checks, diff
