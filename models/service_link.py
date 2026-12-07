from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.database import Base


class ServiceLink(Base):
    """One button on a service card.

    kind "property": a hotel tile (e.g. MX · Maxwell Reserve · Open)
    kind "backend":  the one "Back end access" row under the tiles (every service has exactly one)
    """
    __tablename__ = "service_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="property")
    code: Mapped[str] = mapped_column(String(10), default="")      # short badge, e.g. "MX"
    label: Mapped[str] = mapped_column(String(150), default="")    # e.g. "Maxwell Reserve"
    url: Mapped[str] = mapped_column(String(1000))
    admin_only: Mapped[bool] = mapped_column(Boolean, default=False)  # no longer used; kept so older databases still match
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    service = relationship("Service", back_populates="links")