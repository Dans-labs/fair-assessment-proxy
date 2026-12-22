from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from fair_assessment_proxy.db import AsyncSessionLocal
from fair_assessment_proxy.models import Assessment

router = APIRouter(prefix="/report", tags=["Reports"])


class AssessmentReport(BaseModel):
    pid: str
    assessment_count: int
    latest_created_at: datetime


class ReportResponse(BaseModel):
    total_pids: int
    total_assessments: int
    items: list[AssessmentReport]


@router.get("", response_model=ReportResponse)
async def get_report(
    limit: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReportResponse:
    """List PIDs with stored assessments, ordered by latest creation date."""
    assessment_count = func.count(Assessment.id).label("assessment_count")
    latest_created_at = func.max(Assessment.created_at).label("latest_created_at")

    stmt = (
        select(
            Assessment.pid,
            assessment_count,
            latest_created_at,
        )
        .group_by(Assessment.pid)
        .order_by(latest_created_at.desc(), Assessment.pid.asc())
        .offset(offset)
    )

    if limit is not None:
        stmt = stmt.limit(limit)

    totals_stmt = select(
        func.count(func.distinct(Assessment.pid)).label("total_pids"),
        func.count(Assessment.id).label("total_assessments"),
    )

    async with AsyncSessionLocal() as db:
        totals = (await db.execute(totals_stmt)).one()
        result = await db.execute(stmt)

        return ReportResponse(
            total_pids=totals.total_pids,
            total_assessments=totals.total_assessments,
            items=[AssessmentReport(**row) for row in result.mappings()],
        )
