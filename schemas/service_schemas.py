from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from utils.validators import validate_http_url

OpenMode = Literal["embed", "same_tab"]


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


class ServiceCreate(BaseModel):
    department_id: int
    name: str = Field(min_length=1, max_length=150)
    description: str = ""
    url: str
    image_url: str | None = None
    open_mode: OpenMode = "embed"
    sort_order: int = 0
    is_active: bool = True

    @field_validator("url")
    @classmethod
    def _check_url(cls, v):
        return validate_http_url(v)


class ServiceUpdate(BaseModel):
    department_id: int | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    url: str | None = None
    image_url: str | None = None
    open_mode: OpenMode | None = None
    sort_order: int | None = None
    is_active: bool | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, v):
        return None if v is None else validate_http_url(v)
