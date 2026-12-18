"""YAML suite loader and report serialization utilities."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

from evalgate.models import EvalSuite, RunReport


def load_suite(path: str | Path) -> EvalSuite:
    """Load and validate an EvalSuite from a YAML file."""
    suite_path = Path(path)
    if not suite_path.exists():
        raise FileNotFoundError(f"Suite file not found: {suite_path}")
    raw = yaml.safe_load(suite_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Suite YAML must be a mapping: {suite_path}")
    return EvalSuite.model_validate(raw)


def load_report(path: str | Path) -> RunReport:
    """Load a previously saved RunReport JSON (used as baseline)."""
    report_path = Path(path)
    if not report_path.exists():
        raise FileNotFoundError(f"Report file not found: {report_path}")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    return RunReport.model_validate(data)


def save_report_json(report: RunReport, path: str | Path) -> Path:
    """Persist a RunReport to JSON."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return out
