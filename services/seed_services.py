"""Creates tables and seeds the first admin, the departments and the example services.

Safe to run on every start: it only adds what is missing and never overwrites admin edits.
"""
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from auth.security import hash_password
from db.database import Base, SessionLocal, engine
from models import Department, Service, ServiceLink, User
from utils.config import settings
from utils.validators import slugify

DEPARTMENTS = [
    ("Engineering", "Maintenance, preventive care and building systems."),
    ("Finance", "Accounts, budgets, payables and reporting."),
    ("HR", "People, hiring, training and staff welfare."),
    ("Marketing", "Brand, campaigns, content and guest outreach."),
    ("Operations", "Front office, housekeeping, F&B and day-to-day running."),
    ("Procurement", "Purchasing, vendors and inventory."),
    ("Reservations", "Bookings, pre-arrival and guest communication."),
    ("Revenue", "Pricing, forecasting and distribution."),
    ("Sales", "Corporate accounts, groups and events."),
    ("Trinity", "Trinity team tools and workspace."),
]

# (department, name, description, url) — added once, on first seed only
EXAMPLE_SERVICES = [
    ("Operations", "The Maxwell Reserve — In-Room Dining",
     "Staff console for in-room dining QR orders.", "https://ai.thegarchagroup.com/ird-qr-app/staff"),
    ("Operations", "Walking Map",
     "Walking map for The Serangoon House & The Vagabond Club.", "https://ai.thegarchagroup.com/walkingmap-sh-vb/"),
    ("Engineering", "RPM",
     "Engineering maintenance tracker.", "https://ai.thegarchagroup.com/rpm/"),
    ("Reservations", "Pre-Arrival",
     "Pre-arrival guest emails and requests.", "https://ai.thegarchagroup.com/prearrival/"),
]


def ensure_tables() -> None:
    import models  # noqa: F401  (registers models on Base)
    Base.metadata.create_all(bind=engine)
    _upgrade_existing_db()


def _upgrade_existing_db() -> None:
    """Brings a database made by an earlier version up to date. Safe to run every start."""
    cols = {c["name"] for c in inspect(engine).get_columns("services")}
    new_cols = {
        "admin_only": "BOOLEAN NOT NULL DEFAULT FALSE",
        "public_title": "VARCHAR(150) NOT NULL DEFAULT ''",
        "public_subtitle": "VARCHAR(300) NOT NULL DEFAULT ''",
        "public_button": "VARCHAR(60) NOT NULL DEFAULT ''",
        "accent": "VARCHAR(20) NOT NULL DEFAULT ''",
    }
    with engine.begin() as conn:
        for name, ddl in new_cols.items():
            if name not in cols:
                conn.execute(text(f"ALTER TABLE services ADD COLUMN {name} {ddl}"))
    # Services from before multi-link cards had a single URL: turn it into their first link
    with SessionLocal() as db:
        for svc in db.scalars(select(Service).where(~Service.links.any())):
            if svc.url:
                svc.links = [ServiceLink(kind="property", url=svc.url, sort_order=0)]
        db.commit()


def _seed_admin(db: Session) -> None:
    if db.scalar(select(User.id).where(User.is_admin.is_(True))):
        return
    db.add(User(
        username=settings.ADMIN_USERNAME, full_name="Administrator", email=settings.ADMIN_EMAIL,
        hashed_password=hash_password(settings.ADMIN_PASSWORD), is_admin=True, is_active=True,
    ))


def _seed_departments(db: Session) -> bool:
    """Returns True when this is the very first seed."""
    first_run = db.scalar(select(Department.id)) is None
    existing = {d.slug for d in db.scalars(select(Department))}
    if first_run:
        for i, (name, desc) in enumerate(DEPARTMENTS):
            if slugify(name) not in existing:
                db.add(Department(name=name, slug=slugify(name), description=desc, sort_order=i))
    return first_run


def _seed_services(db: Session) -> None:
    by_name = {d.name: d for d in db.scalars(select(Department))}
    for i, (dept_name, name, desc, url) in enumerate(EXAMPLE_SERVICES):
        dept = by_name.get(dept_name)
        if dept:
            db.add(Service(department_id=dept.id, name=name, description=desc, url=url, sort_order=i,
                           links=[ServiceLink(kind="property", url=url, sort_order=0)]))


def run() -> None:
    ensure_tables()
    with SessionLocal() as db:
        _seed_admin(db)
        first_run = _seed_departments(db)
        db.flush()
        if first_run:
            _seed_services(db)
        db.commit()