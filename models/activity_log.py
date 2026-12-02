from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from db.database import Base


class ActivityLog(Base):
    """Who changed what in the portal (departments, services, admins, logins). Never stores passwords."""
    __tablename__ = "activity_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    actor: Mapped[str] = mapped_column(String(80))              # admin username
    action: Mapped[str] = mapped_column(String(30))             # created / updated / deleted / imported / viewed password
    entity_type: Mapped[str] = mapped_column(String(30))        # department / service / admin / login
    entity_name: Mapped[str] = mapped_column(String(255), default="")
    details: Mapped[str] = mapped_column(Text, default="")