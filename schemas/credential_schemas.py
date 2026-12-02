from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CredentialOut(BaseModel):
    """Listing never includes the password; fetch it with /admin/credentials/{id}/password."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    app_name: str
    role: str
    username: str
    login_url: str
    notes: str
    sort_order: int
    created_at: datetime | None = None
    updated_at: datetime | None = None


class CredentialCreate(BaseModel):
    app_name: str = Field(min_length=1, max_length=150)
    role: str = Field(default="", max_length=150)
    username: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=500)
    login_url: str = Field(default="", max_length=1000)
    notes: str = ""
    sort_order: int = 0


class CredentialUpdate(BaseModel):
    """All optional; password only changes when sent and not empty."""
    app_name: str | None = Field(default=None, min_length=1, max_length=150)
    role: str | None = Field(default=None, max_length=150)
    username: str | None = Field(default=None, min_length=1, max_length=255)
    password: str | None = Field(default=None, max_length=500)
    login_url: str | None = Field(default=None, max_length=1000)
    notes: str | None = None
    sort_order: int | None = None


class CredentialImport(BaseModel):
    items: list[CredentialCreate] = Field(min_length=1, max_length=500)


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    actor: str
    action: str
    entity_type: str
    entity_name: str
    details: str