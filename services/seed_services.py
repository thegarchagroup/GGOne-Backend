"""Creates tables and seeds the first admin, the departments and the example services.

Safe to run on every start: it only adds what is missing and never overwrites admin edits.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.security import hash_password
from db.database import Base, SessionLocal, engine
from models import Department, Service, User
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
            db.add(Service(department_id=dept.id, name=name, description=desc, url=url, sort_order=i))


def run() -> None:
    ensure_tables()
    with SessionLocal() as db:
        _seed_admin(db)
        first_run = _seed_departments(db)
        db.flush()
        if first_run:
            _seed_services(db)
        db.commit()
