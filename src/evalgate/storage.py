"""SQLAlchemy 2.0 persistence layer (MySQL 8.0 default, compatible with SQLite for tests)."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    desc,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from evalgate.loader import load_suite
from evalgate.models import EvalSuite, RunReport

DEFAULT_MYSQL_URL = "mysql+pymysql://root:root@127.0.0.1:3306/evalgate?charset=utf8mb4"


class Base(DeclarativeBase):
    """Base ORM class for EvalGate tables."""


class SuiteRecord(Base):
    __tablename__ = "eg_suites"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    yaml_content: Mapped[str] = mapped_column(Text, nullable=False)
    case_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )


class RunRecord(Base):
    __tablename__ = "eg_runs"

    run_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    suite_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("eg_suites.id", ondelete="CASCADE"), index=True, nullable=False
    )
    suite_name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_label: Mapped[str] = mapped_column(String(255), nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    passed: Mapped[int] = mapped_column(Integer, nullable=False)
    failed: Mapped[int] = mapped_column(Integer, nullable=False)
    pass_rate: Mapped[float] = mapped_column(Float, nullable=False)
    p50_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    gate_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    baseline_run_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), index=True, nullable=False
    )


class BaselineRecord(Base):
    __tablename__ = "eg_baselines"

    suite_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("eg_suites.id", ondelete="CASCADE"), primary_key=True
    )
    run_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("eg_runs.run_id", ondelete="CASCADE"), nullable=False
    )
    set_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )


class CaseResultRecord(Base):
    __tablename__ = "eg_case_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("eg_runs.run_id", ondelete="CASCADE"), index=True, nullable=False
    )
    case_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    assertions_json: Mapped[str] = mapped_column(Text, nullable=False)


def slugify_suite_id(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip().lower()).strip("-")
    return (slug or "default-suite")[:64]


class EvalStore:
    """Repository wrapping SQLAlchemy 2.0 sessions for MySQL (or SQLite in tests)."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.environ.get("EVALGATE_DATABASE_URL", DEFAULT_MYSQL_URL)
        connect_args: dict[str, Any] = {}
        if self.database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        self.engine = create_engine(
            self.database_url,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)

    def init_db(self) -> None:
        Base.metadata.create_all(self.engine)

    def seed_example_suite(self, example_yaml_path: Path) -> None:
        """Seed the built-in demo suite once if the database has no suites yet."""
        if not example_yaml_path.exists():
            return
        with self.SessionLocal() as session:
            existing = session.scalar(select(SuiteRecord.id).limit(1))
            if existing is not None:
                return
        content = example_yaml_path.read_text(encoding="utf-8")
        suite = load_suite(example_yaml_path)
        self.upsert_suite(suite_id="customer-support-demo", suite=suite, yaml_content=content)

    def upsert_suite(
        self,
        *,
        suite_id: str | None,
        suite: EvalSuite,
        yaml_content: str,
    ) -> dict[str, Any]:
        sid = suite_id or slugify_suite_id(suite.name)
        now = datetime.now(timezone.utc)
        with self.SessionLocal() as session:
            rec = session.get(SuiteRecord, sid)
            if rec is None:
                rec = SuiteRecord(
                    id=sid,
                    name=suite.name,
                    description=suite.description,
                    yaml_content=yaml_content,
                    case_count=len(suite.cases),
                    updated_at=now,
                )
                session.add(rec)
            else:
                rec.name = suite.name
                rec.description = suite.description
                rec.yaml_content = yaml_content
                rec.case_count = len(suite.cases)
                rec.updated_at = now
            session.commit()
            return self._suite_to_dict(session, rec)

    def list_suites(self) -> list[dict[str, Any]]:
        with self.SessionLocal() as session:
            rows = session.scalars(select(SuiteRecord).order_by(desc(SuiteRecord.updated_at))).all()
            return [self._suite_to_dict(session, r) for r in rows]

    def get_suite(self, suite_id: str) -> dict[str, Any] | None:
        with self.SessionLocal() as session:
            rec = session.get(SuiteRecord, suite_id)
            return self._suite_to_dict(session, rec) if rec else None

    def delete_suite(self, suite_id: str) -> bool:
        with self.SessionLocal() as session:
            rec = session.get(SuiteRecord, suite_id)
            if rec is None:
                return False
            session.delete(rec)
            session.commit()
            return True

    def save_run(self, suite_id: str, report: RunReport) -> None:
        now = datetime.now(timezone.utc)
        with self.SessionLocal() as session:
            run_rec = RunRecord(
                run_id=report.run_id,
                suite_id=suite_id,
                suite_name=report.suite_name,
                target_label=report.target_label,
                total=report.total,
                passed=report.passed,
                failed=report.failed,
                pass_rate=report.pass_rate,
                p50_latency_ms=report.p50_latency_ms,
                p95_latency_ms=report.p95_latency_ms,
                gate_passed=report.gate_passed,
                baseline_run_id=report.baseline_diff.baseline_run_id if report.baseline_diff else None,
                report_json=report.model_dump_json(),
                created_at=now,
            )
            session.add(run_rec)
            for item in report.results:
                session.add(
                    CaseResultRecord(
                        run_id=report.run_id,
                        case_id=item.case_id,
                        category=item.category,
                        passed=item.passed,
                        latency_ms=item.latency_ms,
                        assertions_json=json.dumps(
                            [a.model_dump() for a in item.assertions], ensure_ascii=False
                        ),
                    )
                )
            session.commit()

    def list_runs(self, suite_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self.SessionLocal() as session:
            stmt = select(RunRecord).order_by(desc(RunRecord.created_at)).limit(limit)
            if suite_id:
                stmt = stmt.where(RunRecord.suite_id == suite_id)
            rows = session.scalars(stmt).all()
            baselines = {
                b.suite_id: b.run_id for b in session.scalars(select(BaselineRecord)).all()
            }
            return [
                {
                    "run_id": r.run_id,
                    "suite_id": r.suite_id,
                    "suite_name": r.suite_name,
                    "target_label": r.target_label,
                    "total": r.total,
                    "passed": r.passed,
                    "failed": r.failed,
                    "pass_rate": r.pass_rate,
                    "p50_latency_ms": r.p50_latency_ms,
                    "p95_latency_ms": r.p95_latency_ms,
                    "gate_passed": r.gate_passed,
                    "baseline_run_id": r.baseline_run_id,
                    "is_baseline": baselines.get(r.suite_id) == r.run_id,
                    "created_at": r.created_at.isoformat(),
                }
                for r in rows
            ]

    def get_run(self, run_id: str) -> tuple[str, RunReport] | None:
        with self.SessionLocal() as session:
            rec = session.get(RunRecord, run_id)
            if rec is None:
                return None
            return rec.suite_id, RunReport.model_validate_json(rec.report_json)

    def set_baseline(self, suite_id: str, run_id: str) -> bool:
        with self.SessionLocal() as session:
            run_rec = session.get(RunRecord, run_id)
            if run_rec is None or run_rec.suite_id != suite_id:
                return False
            existing = session.get(BaselineRecord, suite_id)
            now = datetime.now(timezone.utc)
            if existing is None:
                session.add(BaselineRecord(suite_id=suite_id, run_id=run_id, set_at=now))
            else:
                existing.run_id = run_id
                existing.set_at = now
            session.commit()
            return True

    def get_baseline_run(self, suite_id: str) -> RunReport | None:
        with self.SessionLocal() as session:
            base = session.get(BaselineRecord, suite_id)
            if base is None:
                return None
            run_rec = session.get(RunRecord, base.run_id)
            if run_rec is None:
                return None
            return RunReport.model_validate_json(run_rec.report_json)

    def get_dashboard_summary(self) -> dict[str, Any]:
        with self.SessionLocal() as session:
            suites = session.scalars(select(SuiteRecord)).all()
            runs = session.scalars(
                select(RunRecord).order_by(desc(RunRecord.created_at)).limit(20)
            ).all()
            total_runs = len(runs)
            gate_passed_count = sum(1 for r in runs if r.gate_passed)
            avg_pass_rate = (
                round(sum(r.pass_rate for r in runs) / total_runs, 4) if total_runs else 0.0
            )
            avg_p95 = (
                round(sum(r.p95_latency_ms for r in runs) / total_runs, 1) if total_runs else 0.0
            )
            trend = [
                {
                    "run_id": r.run_id,
                    "suite_name": r.suite_name,
                    "pass_rate": round(r.pass_rate * 100, 1),
                    "p95_latency_ms": round(r.p95_latency_ms, 1),
                    "gate_passed": r.gate_passed,
                    "created_at": r.created_at.strftime("%m-%d %H:%M"),
                }
                for r in reversed(runs[:14])
            ]
            return {
                "suite_count": len(suites),
                "recent_run_count": total_runs,
                "gate_pass_rate": round(gate_passed_count / total_runs, 4) if total_runs else 0.0,
                "avg_case_pass_rate": avg_pass_rate,
                "avg_p95_latency_ms": avg_p95,
                "trend": trend,
            }

    @staticmethod
    def _suite_to_dict(session: Session, rec: SuiteRecord) -> dict[str, Any]:
        base = session.get(BaselineRecord, rec.id)
        return {
            "id": rec.id,
            "name": rec.name,
            "description": rec.description,
            "yaml_content": rec.yaml_content,
            "case_count": rec.case_count,
            "baseline_run_id": base.run_id if base else None,
            "updated_at": rec.updated_at.isoformat(),
        }
