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
    admin_only: bool = False

    @field_validator("url")
    @classmethod
    def _check_url(cls, v):
        return validate_http_url(v)


class ServiceLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    code: str
    label: str
    url: str
    admin_only: bool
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
    admin_only: bool
    links: list[ServiceLinkOut] = []


class ServiceCreate(BaseModel):
    department_id: int
    name: str = Field(min_length=1, max_length=150)
    description: str = ""
    image_url: str | None = None
    open_mode: OpenMode = "embed"
    sort_order: int = 0
    is_active: bool = True
    admin_only: bool = False
    links: list[ServiceLinkIn] = Field(min_length=1, max_length=20)


class ServiceUpdate(BaseModel):
    """All fields optional. `links`, when sent, replaces the whole list."""
    department_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    image_url: str | None = None
    open_mode: OpenMode | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    admin_only: bool | None = None
    links: list[ServiceLinkIn] | None = Field(default=None, min_length=1, max_length=20)