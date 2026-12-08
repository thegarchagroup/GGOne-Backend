from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from utils.validators import validate_http_url

OpenMode = Literal["embed", "same_tab"]
LinkKind = Literal["property", "backend"]


class ServiceLinkIn(BaseModel):
    kind: LinkKind = "property"
    code: str = Field(default="", max_length=10)
    label: str = Field(default="", max_length=150)
    url: str

    @field_validator("url")
    @classmethod
    def _check_url(cls, v):
        return validate_http_url(v)


def check_link_set(links: list[ServiceLinkIn]) -> list[ServiceLinkIn]:
    """A service has a public link, a back-end link, or both (at most one of each)."""
    if sum(l.kind == "property" for l in links) > 1:
        raise ValueError("Only one public link is allowed")
    if sum(l.kind == "backend" for l in links) > 1:
        raise ValueError("Only one back-end link is allowed")
    return links


Accent = Literal["", "navy", "brown", "green", "burgundy", "slate", "plum", "teal"]


class ServiceLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    code: str
    label: str
    url: str
    sort_order: int


class ServiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    department_id: int
    department_name: str = ""
    name: str
    description: str
    url: str
    image_url: str | None
    open_mode: str
    sort_order: int
    is_active: bool
    public_title: str = ""
    public_subtitle: str = ""
    public_button: str = ""
    accent: str = ""
    links: list[ServiceLinkOut] = []


class ServiceCreate(BaseModel):
    department_id: int
    name: str = Field(min_length=1, max_length=150)
    description: str = ""
    image_url: str | None = None
    open_mode: OpenMode = "embed"
    sort_order: int = 0
    is_active: bool = True
    public_title: str = Field(default="", max_length=150)
    public_subtitle: str = Field(default="", max_length=300)
    public_button: str = Field(default="", max_length=60)
    accent: Accent = ""
    links: list[ServiceLinkIn] = Field(min_length=1, max_length=2)

    @field_validator("links")
    @classmethod
    def _check_links(cls, v):
        return check_link_set(v)


class ServiceUpdate(BaseModel):
    """All fields optional. `links`, when sent, replaces the whole list."""
    department_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    image_url: str | None = None
    open_mode: OpenMode | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    public_title: str | None = Field(default=None, max_length=150)
    public_subtitle: str | None = Field(default=None, max_length=300)
    public_button: str | None = Field(default=None, max_length=60)
    accent: Accent | None = None
    links: list[ServiceLinkIn] | None = Field(default=None, min_length=1, max_length=2)

    @field_validator("links")
    @classmethod
    def _check_links(cls, v):
        return None if v is None else check_link_set(v)