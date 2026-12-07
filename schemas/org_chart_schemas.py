"""Shape of the org chart. Validated on every save so a bad edit can never break the page.

Chart
 ├─ leaders            Chairman, CEO … (top of every hotel tab)
 ├─ legend_notes       footnotes under the legend
 ├─ shared             sections that are the same for every hotel (HR, Marketing, Commercial, Finance, IT…)
 └─ properties[]       one per hotel (VB, SH, MX): colour + its Hotel Operations section
Section = name, note (phone line etc.), people[], boxes[] (bullet lists), subsections[] (nested sections)
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

S = lambda n: Field(default="", max_length=n)  # noqa: E731


class Person(BaseModel):
    id: str = S(40)
    name: str = Field(max_length=120)
    title: str = S(200)
    emails: list[str] = Field(default_factory=list, max_length=6)
    phone: str = S(120)
    codes: str = S(300)                 # "A: MXOP, MXCT" / "M: VBFO" (cost-centre approver / maker)
    note: str = S(200)                  # e.g. "Reports to Jocelyn"
    lead: bool = False                  # gold card (head of the section)
    status: Literal["", "joining", "vacant", "leaving"] = ""
    status_date: str = S(20)            # e.g. "17/12"
    badges: list[Literal["REMOTE", "EXTERNAL", "IN-HOUSE", "PART-TIME"]] = Field(default_factory=list)


class ListGroup(BaseModel):
    label: str = S(120)                 # e.g. "CHEF DE PARTIE"
    names: list[str] = Field(default_factory=list, max_length=80)


class Box(BaseModel):
    id: str = S(40)
    heading: str = S(80)                # e.g. "ON-SITE", "AC TEAM", "OUTSOURCED"
    codes: str = S(300)
    groups: list[ListGroup] = Field(default_factory=list, max_length=30)


class Section(BaseModel):
    id: str = S(40)
    name: str = Field(max_length=120)
    note: str = S(400)                  # e.g. "DP 8866 0549 · 1 DP" (can be several lines)
    people: list[Person] = Field(default_factory=list, max_length=60)
    boxes: list[Box] = Field(default_factory=list, max_length=20)
    subsections: list["Section"] = Field(default_factory=list, max_length=20)


Section.model_rebuild()


class Leader(BaseModel):
    id: str = S(40)
    initials: str = S(4)
    name: str = Field(max_length=120)
    title: str = S(200)
    email: str = S(200)
    phone: str = S(60)


class Property(BaseModel):
    id: str = S(40)
    code: str = Field(max_length=6)     # "VB"
    name: str = Field(max_length=120)   # "The Vagabond Club"
    color: str = Field(default="#1452a8", pattern=r"^#[0-9a-fA-F]{6}$")
    operations: Section                 # "HOTEL OPERATIONS · …": head person(s) + department sections


class OrgChartData(BaseModel):
    eyebrow: str = S(120)
    updated_label: str = S(40)          # shown as "Updated …"; set automatically on save
    leaders: list[Leader] = Field(default_factory=list, max_length=10)
    legend_notes: list[str] = Field(default_factory=list, max_length=20)
    shared: list[Section] = Field(default_factory=list, max_length=30)
    properties: list[Property] = Field(default_factory=list, min_length=1, max_length=12)


class OrgChartSave(BaseModel):
    title: str = Field(default="Organisation Chart", min_length=1, max_length=150)
    data: OrgChartData
    department_ids: list[int] | None = None   # None = keep the current departments


class OrgChartOut(BaseModel):
    title: str
    data: OrgChartData
    updated_at: datetime | None = None
    updated_by: str = ""
    department_ids: list[int] = []
    departments: list[dict] = []


class RevisionOut(BaseModel):
    id: int
    saved_at: datetime
    saved_by: str
    people_count: int