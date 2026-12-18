"""EvalGate CLI entry point (`evalgate run`, `evalgate diff`, `evalgate serve`)."""

from __future__ import annotations

import sys
from pathlib import Path

import click
import uvicorn
from rich.console import Console

from evalgate import __version__
from evalgate.api import create_app
from evalgate.gate import compute_baseline_diff
from evalgate.loader import load_report, load_suite, save_report_json
from evalgate.reporter import print_terminal_report, write_html_report
from evalgate.runner import run_suite

console = Console()


@click.group()
@click.version_option(version=__version__, prog_name="evalgate")
def main() -> None:
    """EvalGate — Unified Quality Gate & AI Agent Evaluation Platform."""


@main.command()
@click.argument("suite_path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--entrypoint",
    default=None,
    help="Override Python target entrypoint (e.g. examples.demo_agent:handle_v2_regressed).",
)
@click.option(
    "--category",
    default=None,
    help="Run only cases belonging to a specific category.",
)
@click.option(
    "--baseline",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
    help="Path to a baseline report JSON for regression diffing & gate enforcement.",
)
@click.option(
    "--save-json",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Save run report JSON (can be reused as a future baseline).",
)
@click.option(
    "--html",
    "html_path",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write standalone single-file HTML report.",
)
def run(
    suite_path: Path,
    entrypoint: str | None,
    category: str | None,
    baseline: Path | None,
    save_json: Path | None,
    html_path: Path | None,
) -> None:
    """Execute an evaluation suite and enforce release quality gates (CI exit code 0/1)."""
    suite = load_suite(suite_path)
    if entrypoint:
        suite.target.type = "python"
        suite.target.entrypoint = entrypoint

    baseline_report = load_report(baseline) if baseline else None
    report = run_suite(
        suite,
        baseline=baseline_report,
        base_dir=suite_path.resolve().parent.parent,
        category_filter=category,
    )

    print_terminal_report(report, console=console)

    if save_json:
        saved = save_report_json(report, save_json)
        console.print(f"[dim]JSON report saved to: {saved}[/dim]")
    if html_path:
        written = write_html_report(report, html_path)
        console.print(f"[dim]HTML report saved to: {written}[/dim]")

    if not report.gate_passed:
        sys.exit(1)


@main.command()
@click.argument("baseline_json", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("candidate_json", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def diff(baseline_json: Path, candidate_json: Path) -> None:
    """Compare two saved RunReport JSON files and highlight regressions."""
    base = load_report(baseline_json)
    cand = load_report(candidate_json)
    delta = compute_baseline_diff(cand, base)

    console.print(
        f"[bold]Baseline:[/bold] {base.run_id} ({base.pass_rate:.1%}, P95={base.p95_latency_ms:.0f}ms)"
    )
    console.print(
        f"[bold]Candidate:[/bold] {cand.run_id} ({cand.pass_rate:.1%}, P95={cand.p95_latency_ms:.0f}ms)"
    )
    console.print(
        f"[bold]Delta:[/bold] pass_rate={delta.pass_rate_delta:+.1%}, "
        f"p95_latency={delta.p95_latency_delta_ms:+.0f}ms"
    )
    console.print(f"[red]Regressed ({len(delta.regressed_cases)}):[/red] {delta.regressed_cases or 'None'}")
    console.print(f"[green]Fixed ({len(delta.fixed_cases)}):[/green] {delta.fixed_cases or 'None'}")

    if delta.regressed_cases:
        sys.exit(1)


@main.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="Bind host.")
@click.option("--port", "-p", default=8800, show_default=True, type=int, help="Bind port.")
@click.option(
    "--database-url",
    default=None,
    help="SQLAlchemy database URL (overrides EVALGATE_DATABASE_URL).",
)
def serve(host: str, port: int, database_url: str | None) -> None:
    """Launch the EvalGate FastAPI Web Platform."""
    console.print(f"[bold cyan]EvalGate Platform v{__version__}[/bold cyan]")
    console.print(f"Web UI & API Docs: [bold]http://{host}:{port}[/bold]  (Swagger: /docs)")
    app = create_app(database_url=database_url)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
