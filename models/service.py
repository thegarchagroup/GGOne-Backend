from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.database import Base


class Service(Base):
    """A web application linked under a department. Its buttons live in `links`."""
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    # First link's URL, kept in sync automatically (older databases have this column as required)
    url: Mapped[str] = mapped_column(String(1000), default="")
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # "embed": shown inside the portal (iframe) | "same_tab": the browser navigates to it
    open_mode: Mapped[str] = mapped_column(String(20), default="embed")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    # The public panel on the card (title, the line under it, button text) and its colour
    public_title: Mapped[str] = mapped_column(String(150), default="")
    public_subtitle: Mapped[str] = mapped_column(String(300), default="")
    public_button: Mapped[str] = mapped_column(String(60), default="")
    accent: Mapped[str] = mapped_column(String(20), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)   # False = hidden from the portal
    admin_only: Mapped[bool] = mapped_column(Boolean, default=False)  # no longer used; kept so older databases still match

    department = relationship("Department", back_populates="services")
    links = relationship(
        "ServiceLink", back_populates="service", cascade="all, delete-orphan",
        passive_deletes=True, order_by="ServiceLink.sort_order",
    )