from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.database import Base


def _now():
    return datetime.now(timezone.utc)


# One org chart can be shown under several departments (HR, Operations…). It is stored once,
# so an edit made from any of those departments is the same edit everywhere.
org_chart_departments = Table(
    "org_chart_departments",
    Base.metadata,
    Column("org_chart_id", ForeignKey("org_charts.id", ondelete="CASCADE"), primary_key=True),
    Column("department_id", ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True),
)


class OrgChart(Base):
    __tablename__ = "org_charts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(150), default="Organisation Chart")
    data: Mapped[str] = mapped_column(Text)                 # JSON, shape = schemas.org_chart_schemas.OrgChartData
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_by: Mapped[str] = mapped_column(String(80), default="")

    departments = relationship("Department", secondary=org_chart_departments, order_by="Department.sort_order")
    revisions = relationship("OrgChartRevision", back_populates="org_chart", cascade="all, delete-orphan",
                             passive_deletes=True, order_by="OrgChartRevision.saved_at.desc()")


class OrgChartRevision(Base):
    """A copy of the chart as it was before each save, so an admin can go back."""
    __tablename__ = "org_chart_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_chart_id: Mapped[int] = mapped_column(ForeignKey("org_charts.id", ondelete="CASCADE"), index=True)
    data: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(150), default="")
    saved_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    saved_by: Mapped[str] = mapped_column(String(80), default="")
    people_count: Mapped[int] = mapped_column(Integer, default=0)

    org_chart = relationship("OrgChart", back_populates="revisions")