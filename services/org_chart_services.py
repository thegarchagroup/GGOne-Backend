"""The org chart: one record, shown under every linked department, with a revision kept on each save."""
import json
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Department, OrgChart, OrgChartRevision, User
from schemas.org_chart_schemas import OrgChartData, OrgChartOut, OrgChartSave, Section

MAX_REVISIONS = 50


def _count_people(data: OrgChartData) -> int:
    def walk(sec: Section) -> int:
        return len(sec.people) + sum(len(g.names) for b in sec.boxes for g in b.groups) + sum(walk(s) for s in sec.subsections)
    return len(data.leaders) + sum(walk(s) for s in data.shared) + sum(walk(p.operations) for p in data.properties)


def get_chart(db: Session) -> OrgChart | None:
    return db.scalar(select(OrgChart).order_by(OrgChart.id).limit(1))


def to_out(chart: OrgChart) -> OrgChartOut:
    return OrgChartOut(
        title=chart.title, data=OrgChartData.model_validate(json.loads(chart.data)),
        updated_at=chart.updated_at, updated_by=chart.updated_by,
        department_ids=[d.id for d in chart.departments],
        departments=[{"id": d.id, "name": d.name, "slug": d.slug} for d in chart.departments],
    )


def save_chart(db: Session, body: OrgChartSave, actor: User) -> tuple[OrgChart, int, int]:
    """Creates or replaces the chart. Returns (chart, people before, people after)."""
    chart = get_chart(db)
    before = 0
    if chart:
        old = OrgChartData.model_validate(json.loads(chart.data))
        before = _count_people(old)
        # keep what it looked like before this save
        db.add(OrgChartRevision(org_chart_id=chart.id, data=chart.data, title=chart.title,
                                saved_at=chart.updated_at, saved_by=chart.updated_by, people_count=before))
    else:
        chart = OrgChart()
        db.add(chart)

    now = datetime.now(timezone.utc)
    data = body.data.model_copy(update={"updated_label": now.strftime("%d/%m/%Y")})
    chart.title = body.title.strip()
    chart.data = data.model_dump_json()
    chart.updated_at = now
    chart.updated_by = actor.username
    if body.department_ids is not None:
        ids = list(dict.fromkeys(body.department_ids))
        depts = list(db.scalars(select(Department).where(Department.id.in_(ids)))) if ids else []
        if len(depts) != len(ids):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "One or more departments do not exist")
        chart.departments = depts
    db.commit()
    db.refresh(chart)
    _trim_revisions(db, chart)
    return chart, before, _count_people(data)


def _trim_revisions(db: Session, chart: OrgChart) -> None:
    for old in chart.revisions[MAX_REVISIONS:]:
        db.delete(old)
    db.commit()


def list_revisions(db: Session) -> list[OrgChartRevision]:
    chart = get_chart(db)
    return list(chart.revisions) if chart else []


def restore_revision(db: Session, revision_id: int, actor: User) -> OrgChart:
    chart = get_chart(db)
    rev = db.get(OrgChartRevision, revision_id)
    if not chart or not rev or rev.org_chart_id != chart.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Version not found")
    body = OrgChartSave(title=rev.title or chart.title, data=OrgChartData.model_validate(json.loads(rev.data)))
    chart, _, _ = save_chart(db, body, actor)
    return chart