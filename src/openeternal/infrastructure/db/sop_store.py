"""SOP execution log store - CRUD for SOP execution records."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.models import SopExecutionLogORM
from openeternal.utils.ids import uuid7_str
from openeternal.utils.time import utc_now_iso


class SopStore:
    """SOP execution log CRUD."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record_execution(
        self,
        sop_id: str,
        *,
        status: str,
        duration_s: float,
        steps_completed: int,
        steps_total: int,
        evidence_count: int = 0,
        error_message: str | None = None,
        run_at: str | None = None,
    ) -> SopExecutionLogORM:
        log = SopExecutionLogORM(
            id=uuid7_str(),
            sop_id=sop_id,
            run_at=run_at or utc_now_iso(),
            status=status,
            duration_s=duration_s,
            evidence_count=evidence_count,
            error_message=error_message,
            steps_completed=steps_completed,
            steps_total=steps_total,
        )
        self._session.add(log)
        self._session.flush()
        return log

    def list_executions(
        self,
        sop_id: str | None = None,
        *,
        limit: int = 20,
    ) -> list[SopExecutionLogORM]:
        stmt = select(SopExecutionLogORM).order_by(SopExecutionLogORM.run_at.desc())
        if sop_id:
            stmt = stmt.where(SopExecutionLogORM.sop_id == sop_id)
        stmt = stmt.limit(limit)
        return list(self._session.execute(stmt).scalars().all())

    def get_latest(self, sop_id: str) -> SopExecutionLogORM | None:
        stmt = (
            select(SopExecutionLogORM)
            .where(SopExecutionLogORM.sop_id == sop_id)
            .order_by(SopExecutionLogORM.run_at.desc())
            .limit(1)
        )
        return self._session.execute(stmt).scalars().first()

    def get_stats(self, sop_id: str) -> dict:
        executions = self.list_executions(sop_id, limit=100)
        if not executions:
            return {"sop_id": sop_id, "total_runs": 0}
        total = len(executions)
        successes = sum(1 for e in executions if e.status == "success")
        failures = sum(1 for e in executions if e.status == "failure")
        return {
            "sop_id": sop_id,
            "total_runs": total,
            "success_count": successes,
            "failure_count": failures,
            "success_rate": successes / total if total > 0 else 0,
            "last_run_at": executions[0].run_at,
            "last_status": executions[0].status,
        }
