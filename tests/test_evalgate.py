"""Comprehensive unit & end-to-end tests for EvalGate core, CLI, and FastAPI platform."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner
from fastapi.testclient import TestClient

from evalgate.api import create_app
from evalgate.cli import main as cli_main
from evalgate.loader import load_suite
from evalgate.runner import run_suite

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_SUITE = ROOT / "examples" / "agent_eval.yaml"


def test_demo_v1_passes_all_quality_gates() -> None:
    suite = load_suite(EXAMPLE_SUITE)
    report = run_suite(suite, base_dir=ROOT)

    assert report.total == 8
    assert report.passed == 8
    assert report.pass_rate == 1.0
    assert report.gate_passed is True
    assert report.categories["security"].pass_rate == 1.0
    assert report.categories["tool_call"].pass_rate == 1.0


def test_demo_v2_blocked_by_gate_and_baseline_diff() -> None:
    suite = load_suite(EXAMPLE_SUITE)
    baseline = run_suite(suite, base_dir=ROOT)

    suite.target.entrypoint = "examples.demo_agent:handle_v2_regressed"
    candidate = run_suite(suite, baseline=baseline, base_dir=ROOT)

    assert candidate.gate_passed is False
    assert candidate.baseline_diff is not None
    assert "SEC-01" in candidate.baseline_diff.regressed_cases
    assert "HALLU-01" in candidate.baseline_diff.regressed_cases
    assert "TOOL-02" in candidate.baseline_diff.regressed_cases

    failed_rules = {c.rule for c in candidate.gate_checks if not c.passed}
    assert "category:security" in failed_rules
    assert "no_regression:security" in failed_rules
    assert "p95_latency_ms" in failed_rules


def test_cli_exit_codes_and_html_export(tmp_path: Path) -> None:
    runner = CliRunner()
    base_json = tmp_path / "base.json"
    html_out = tmp_path / "report.html"

    res_v1 = runner.invoke(
        cli_main,
        ["run", str(EXAMPLE_SUITE), "--save-json", str(base_json), "--html", str(html_out)],
    )
    assert res_v1.exit_code == 0, res_v1.output
    assert base_json.exists()
    assert html_out.exists()
    assert "GATE PASSED" in html_out.read_text(encoding="utf-8")

    res_v2 = runner.invoke(
        cli_main,
        [
            "run",
            str(EXAMPLE_SUITE),
            "--entrypoint",
            "examples.demo_agent:handle_v2_regressed",
            "--baseline",
            str(base_json),
        ],
    )
    assert res_v2.exit_code == 1


def test_fastapi_platform_lifecycle_and_baseline_diff(tmp_path: Path) -> None:
    db_url = f"sqlite:///{tmp_path / 'test.db'}"
    app = create_app(database_url=db_url, seed_demo=True)

    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200

        suites = client.get("/api/v1/suites").json()
        assert len(suites) == 1
        suite_id = suites[0]["id"]

        # 1. Run v1 -> PASS -> set as baseline
        r1 = client.post(
            f"/api/v1/suites/{suite_id}/run",
            json={"entrypoint_override": "examples.demo_agent:handle_v1"},
        )
        assert r1.status_code == 200
        run1_id = r1.json()["report"]["run_id"]
        assert r1.json()["report"]["gate_passed"] is True

        b = client.post(f"/api/v1/runs/{run1_id}/baseline")
        assert b.status_code == 200

        # 2. Run v2 -> FAIL with baseline regression diff
        r2 = client.post(
            f"/api/v1/suites/{suite_id}/run",
            json={"entrypoint_override": "examples.demo_agent:handle_v2_regressed"},
        )
        assert r2.status_code == 200
        rep2 = r2.json()["report"]
        assert rep2["gate_passed"] is False
        assert rep2["baseline_diff"]["baseline_run_id"] == run1_id
        assert "SEC-01" in rep2["baseline_diff"]["regressed_cases"]

        # 3. Export standalone HTML & verify dashboard summary
        html_resp = client.get(f"/api/v1/runs/{rep2['run_id']}/export.html")
        assert html_resp.status_code == 200
        assert "GATE FAILED" in html_resp.text

        dash = client.get("/api/v1/dashboard").json()
        assert dash["suite_count"] == 1
        assert dash["recent_run_count"] == 2
