"""Org chart: open to view; admins edit it. Stored once, shown under every linked department."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.org_chart_schemas import OrgChartOut, OrgChartSave, RevisionOut
from services import activity_services, org_chart_services

router = APIRouter(tags=["Org chart"])


@router.get("/org-chart", response_model=OrgChartOut)
def get_org_chart(db: Session = Depends(get_db)):
    chart = org_chart_services.get_chart(db)
    if not chart:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No org chart yet")
    return org_chart_services.to_out(chart)


@router.put("/admin/org-chart", response_model=OrgChartOut)
def save_org_chart(body: OrgChartSave, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    existed = org_chart_services.get_chart(db) is not None
    chart, before, after = org_chart_services.save_chart(db, body, admin)
    where = ", ".join(d.name for d in chart.departments) or "no department"
    details = (f"People: {before} → {after}" if existed else f"{after} people") + f" · shown under {where}"
    activity_services.log(db, admin, "updated" if existed else "created", "org chart", chart.title, details)
    return org_chart_services.to_out(chart)


@router.get("/admin/org-chart/revisions", response_model=list[RevisionOut])
def list_revisions(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return org_chart_services.list_revisions(db)


@router.post("/admin/org-chart/revisions/{revision_id}/restore", response_model=OrgChartOut)
def restore_revision(revision_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    chart = org_chart_services.restore_revision(db, revision_id, admin)
    activity_services.log(db, admin, "restored", "org chart", chart.title, f"Back to the version saved before #{revision_id}")
    return org_chart_services.to_out(chart)