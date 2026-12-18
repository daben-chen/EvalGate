"""Rich terminal reporter & standalone single-file HTML executive report generator."""

from __future__ import annotations

import html
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from evalgate.models import RunReport


def print_terminal_report(report: RunReport, console: Console | None = None) -> None:
    """Render a concise executive summary table and gate verdict to the terminal."""
    con = console or Console()
    verdict = "[bold green]GATE PASSED[/bold green]" if report.gate_passed else "[bold red]GATE FAILED[/bold red]"
    header_lines = [
        f"[bold]{report.suite_name}[/bold]  (run_id: [cyan]{report.run_id}[/cyan])",
        f"Target: [dim]{report.target_label}[/dim]",
        f"Pass Rate: [bold]{report.pass_rate:.1%}[/bold] ({report.passed}/{report.total})  |  "
        f"Latency P50: [bold]{report.p50_latency_ms:.0f}ms[/bold]  |  "
        f"P95: [bold]{report.p95_latency_ms:.0f}ms[/bold]  |  Verdict: {verdict}",
    ]
    con.print(Panel("\n".join(header_lines), title="EvalGate Report", border_style="blue"))

    # Category summary
    cat_table = Table(title="Category Breakdown", show_header=True, header_style="bold")
    cat_table.add_column("Category")
    cat_table.add_column("Passed / Total", justify="right")
    cat_table.add_column("Pass Rate", justify="right")
    for cat, stats in report.categories.items():
        color = "green" if stats.pass_rate >= 0.9 else ("yellow" if stats.pass_rate >= 0.7 else "red")
        cat_table.add_row(cat, f"{stats.passed}/{stats.total}", f"[{color}]{stats.pass_rate:.1%}[/{color}]")
    con.print(cat_table)

    # Gate checks
    gate_table = Table(title="Quality Gate Checks", show_header=True, header_style="bold")
    gate_table.add_column("Rule")
    gate_table.add_column("Status", justify="center")
    gate_table.add_column("Actual", justify="right")
    gate_table.add_column("Threshold", justify="right")
    gate_table.add_column("Detail")
    for chk in report.gate_checks:
        st = "[green]PASS[/green]" if chk.passed else "[red]FAIL[/red]"
        gate_table.add_row(chk.rule, st, chk.actual, chk.threshold, chk.detail)
    con.print(gate_table)

    # Failed cases detail
    failed_cases = [r for r in report.results if not r.passed]
    if failed_cases:
        fail_table = Table(title=f"Failed Cases ({len(failed_cases)})", show_header=True, header_style="bold red")
        fail_table.add_column("ID")
        fail_table.add_column("Category")
        fail_table.add_column("Name")
        fail_table.add_column("Reason")
        for r in failed_cases:
            if r.error:
                reason = f"Error: {r.error}"
            else:
                reason = "; ".join(a.message for a in r.assertions if not a.passed)
            fail_table.add_row(r.case_id, r.category, r.name, reason)
        con.print(fail_table)


def write_html_report(report: RunReport, path: str | Path) -> Path:
    """Generate a self-contained single-file HTML report (zero external CDN dependencies)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    esc = html.escape

    gate_badge = (
        '<span class="badge pass">GATE PASSED</span>'
        if report.gate_passed
        else '<span class="badge fail">GATE FAILED</span>'
    )

    cat_rows = "\n".join(
        f"<tr><td>{esc(cat)}</td><td>{st.passed}/{st.total}</td>"
        f"<td><strong>{st.pass_rate:.1%}</strong></td></tr>"
        for cat, st in report.categories.items()
    )

    gate_rows = "\n".join(
        f"<tr><td><code>{esc(c.rule)}</code></td>"
        f'<td><span class="badge {"pass" if c.passed else "fail"}">{"PASS" if c.passed else "FAIL"}</span></td>'
        f"<td>{esc(c.actual)}</td><td>{esc(c.threshold)}</td><td>{esc(c.detail)}</td></tr>"
        for c in report.gate_checks
    )

    diff_section = ""
    if report.baseline_diff is not None:
        d = report.baseline_diff
        reg_html = ", ".join(f"<code>{esc(x)}</code>" for x in d.regressed_cases) or "None"
        fix_html = ", ".join(f"<code>{esc(x)}</code>" for x in d.fixed_cases) or "None"
        diff_section = f"""
        <section class="card">
          <h2>Baseline Regression Diff (vs <code>{esc(d.baseline_run_id)}</code>)</h2>
          <div class="kpi-grid">
            <div class="kpi"><div class="kpi-label">Pass Rate Delta</div><div class="kpi-val">{d.pass_rate_delta:+.1%}</div></div>
            <div class="kpi"><div class="kpi-label">P95 Latency Delta</div><div class="kpi-val">{d.p95_latency_delta_ms:+.0f} ms</div></div>
            <div class="kpi"><div class="kpi-label">Regressed Cases</div><div class="kpi-val">{len(d.regressed_cases)}</div></div>
            <div class="kpi"><div class="kpi-label">Fixed Cases</div><div class="kpi-val">{len(d.fixed_cases)}</div></div>
          </div>
          <p class="meta-line"><strong>Regressed:</strong> {reg_html} &nbsp;|&nbsp; <strong>Fixed:</strong> {fix_html}</p>
        </section>
        """

    case_rows = []
    for r in report.results:
        status_badge = (
            '<span class="badge pass">PASS</span>'
            if r.passed
            else '<span class="badge fail">FAIL</span>'
        )
        tools_str = ", ".join(f"{tc.name}({tc.arguments})" for tc in r.tool_calls) or "-"
        if r.error:
            assert_html = f'<div class="assert-fail">Execution Error: {esc(r.error)}</div>'
        else:
            assert_html = "".join(
                f'<div class="{"assert-pass" if a.passed else "assert-fail"}">'
                f'{"✓" if a.passed else "✗"} [{esc(a.type)}] {esc(a.message)}</div>'
                for a in r.assertions
            )
        case_rows.append(
            f"<tr>"
            f"<td><code>{esc(r.case_id)}</code></td>"
            f"<td>{esc(r.category)}</td>"
            f"<td>{status_badge}</td>"
            f"<td><strong>{esc(r.name)}</strong><div class='sub'>In: {esc(r.input[:120])}</div>"
            f"<div class='sub'>Out: {esc(r.output[:180])}</div>"
            f"<div class='sub'>Tools: {esc(tools_str[:120])}</div></td>"
            f"<td>{r.latency_ms:.0f} ms</td>"
            f"<td>{assert_html}</td>"
            f"</tr>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>EvalGate Report — {esc(report.suite_name)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 24px; line-height: 1.5; }}
  .container {{ max-width: 1180px; margin: 0 auto; }}
  header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }}
  h1 {{ font-size: 22px; margin: 0; }}
  h2 {{ font-size: 16px; margin: 0 0 12px 0; color: #1e293b; }}
  .meta-line {{ font-size: 13px; color: #475569; margin-top: 6px; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 18px 20px; margin-bottom: 18px; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 12px; }}
  .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; }}
  .kpi-label {{ font-size: 12px; color: #64748b; }}
  .kpi-val {{ font-size: 22px; font-weight: 700; margin-top: 4px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 600; color: #334155; }}
  code {{ background: #f1f5f9; padding: 1px 5px; border-radius: 4px; font-size: 12px; }}
  .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 700; }}
  .badge.pass {{ background: #dcfce7; color: #166534; }}
  .badge.fail {{ background: #fee2e2; color: #991b1b; }}
  .sub {{ font-size: 12px; color: #475569; margin-top: 2px; word-break: break-word; }}
  .assert-pass {{ color: #15803d; font-size: 12px; }}
  .assert-fail {{ color: #b91c1c; font-size: 12px; font-weight: 600; }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>EvalGate — {esc(report.suite_name)}</h1>
      <div class="meta-line">Run ID: <code>{esc(report.run_id)}</code> &nbsp;|&nbsp; Target: <code>{esc(report.target_label)}</code> &nbsp;|&nbsp; UTC: {esc(report.created_at)}</div>
    </div>
    <div>{gate_badge}</div>
  </header>

  <section class="card">
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Pass Rate</div><div class="kpi-val">{report.pass_rate:.1%}</div></div>
      <div class="kpi"><div class="kpi-label">Passed / Total</div><div class="kpi-val">{report.passed} / {report.total}</div></div>
      <div class="kpi"><div class="kpi-label">P50 Latency</div><div class="kpi-val">{report.p50_latency_ms:.0f} ms</div></div>
      <div class="kpi"><div class="kpi-label">P95 Latency</div><div class="kpi-val">{report.p95_latency_ms:.0f} ms</div></div>
    </div>
  </section>

  {diff_section}

  <section class="card">
    <h2>Quality Gate Checks</h2>
    <table>
      <thead><tr><th>Rule</th><th>Status</th><th>Actual</th><th>Threshold</th><th>Detail</th></tr></thead>
      <tbody>{gate_rows}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Category Breakdown</h2>
    <table>
      <thead><tr><th>Category</th><th>Passed / Total</th><th>Pass Rate</th></tr></thead>
      <tbody>{cat_rows}</tbody>
    </table>
  </section>

  <section class="card">
    <h2>Case Details ({report.total})</h2>
    <table>
      <thead><tr><th>ID</th><th>Category</th><th>Status</th><th>Input / Output / Tools</th><th>Latency</th><th>Assertions</th></tr></thead>
      <tbody>{"".join(case_rows)}</tbody>
    </table>
  </section>
</div>
</body>
</html>
"""
    out.write_text(doc, encoding="utf-8")
    return out
