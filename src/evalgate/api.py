"""FastAPI platform backend serving REST API (/api/v1) and built Vue 3 SPA."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from evalgate import __version__
from evalgate.models import EvalSuite
from evalgate.reporter import write_html_report
from evalgate.runner import run_suite_async
from evalgate.storage import EvalStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEB_DIST_DIR = PROJECT_ROOT / "web" / "dist"
EXAMPLE_YAML = PROJECT_ROOT / "examples" / "agent_eval.yaml"


class SuiteUpsertRequest(BaseModel):
    suite_id: str | None = None
    yaml_content: str


class TriggerRunRequest(BaseModel):
    entrypoint_override: str | None = None
    category: str | None = None
    use_baseline: bool = True


def create_app(database_url: str | None = None, seed_demo: bool = True) -> FastAPI:
    """Create and configure the EvalGate FastAPI application."""
    store = EvalStore(database_url=database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.init_db()
        if seed_demo:
            store.seed_example_suite(EXAMPLE_YAML)
        yield

    app = FastAPI(
        title="EvalGate API",
        version=__version__,
        description="Unified Quality Gate & AI Agent Evaluation Platform",
        lifespan=lifespan,
    )
    app.state.store = store

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/dashboard")
    def dashboard() -> dict[str, Any]:
        return store.get_dashboard_summary()

    @app.get("/api/v1/suites")
    def list_suites() -> list[dict[str, Any]]:
        return store.list_suites()

    @app.get("/api/v1/suites/{suite_id}")
    def get_suite(suite_id: str) -> dict[str, Any]:
        suite = store.get_suite(suite_id)
        if suite is None:
            raise HTTPException(status_code=404, detail=f"Suite '{suite_id}' not found")
        return suite

    @app.post("/api/v1/suites")
    def upsert_suite(req: SuiteUpsertRequest) -> dict[str, Any]:
        try:
            raw = yaml.safe_load(req.yaml_content)
            if not isinstance(raw, dict):
                raise ValueError("YAML root must be a mapping")
            parsed = EvalSuite.model_validate(raw)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=422, detail=f"Invalid suite YAML: {exc}") from exc
        return store.upsert_suite(
            suite_id=req.suite_id,
            suite=parsed,
            yaml_content=req.yaml_content,
        )

    @app.delete("/api/v1/suites/{suite_id}")
    def delete_suite(suite_id: str) -> dict[str, bool]:
        if not store.delete_suite(suite_id):
            raise HTTPException(status_code=404, detail=f"Suite '{suite_id}' not found")
        return {"deleted": True}

    @app.post("/api/v1/suites/{suite_id}/run")
    async def trigger_run(suite_id: str, req: TriggerRunRequest | None = None) -> dict[str, Any]:
        suite_rec = store.get_suite(suite_id)
        if suite_rec is None:
            raise HTTPException(status_code=404, detail=f"Suite '{suite_id}' not found")
        parsed = EvalSuite.model_validate(yaml.safe_load(suite_rec["yaml_content"]))
        opts = req or TriggerRunRequest()
        if opts.entrypoint_override:
            parsed.target.type = "python"
            parsed.target.entrypoint = opts.entrypoint_override

        baseline = store.get_baseline_run(suite_id) if opts.use_baseline else None
        report = await run_suite_async(
            parsed,
            baseline=baseline,
            base_dir=PROJECT_ROOT,
            category_filter=opts.category,
        )
        store.save_run(suite_id, report)
        return {"suite_id": suite_id, "report": report.model_dump()}

    @app.get("/api/v1/runs")
    def list_runs(suite_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        return store.list_runs(suite_id=suite_id, limit=min(max(limit, 1), 100))

    @app.get("/api/v1/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        found = store.get_run(run_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        suite_id, report = found
        base = store.get_baseline_run(suite_id)
        return {
            "suite_id": suite_id,
            "is_baseline": base is not None and base.run_id == run_id,
            "report": report.model_dump(),
        }

    @app.post("/api/v1/runs/{run_id}/baseline")
    def set_baseline(run_id: str) -> dict[str, Any]:
        found = store.get_run(run_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        suite_id, _ = found
        store.set_baseline(suite_id, run_id)
        return {"suite_id": suite_id, "baseline_run_id": run_id}

    @app.get("/api/v1/runs/{run_id}/export.html", response_class=HTMLResponse)
    def export_html(run_id: str) -> HTMLResponse:
        found = store.get_run(run_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        _, report = found
        tmp_path = PROJECT_ROOT / ".evalgate" / f"report-{run_id}.html"
        write_html_report(report, tmp_path)
        return HTMLResponse(content=tmp_path.read_text(encoding="utf-8"))

    # Serve built Vue 3 SPA when present
    if WEB_DIST_DIR.exists() and (WEB_DIST_DIR / "index.html").exists():
        assets_dir = WEB_DIST_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            candidate = WEB_DIST_DIR / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(WEB_DIST_DIR / "index.html")

    return app
