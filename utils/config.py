"""App settings, read once from environment variables / .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


class Settings:
    # Database: SQLite by default; set e.g. postgresql+psycopg2://user:pass@host/db for Postgres
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'portal.db'}")

    # JWT
    JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-only-secret-change-me-in-production-0123456789")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))  # 12 h

    # First admin, created on startup only if no admin exists yet
    ADMIN_USERNAME: str = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "Admin@123")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "")

    # Uploaded card pictures
    UPLOAD_DIR: Path = Path(os.getenv("UPLOAD_DIR", str(BASE_DIR / "uploads")))
    UPLOAD_URL_PREFIX: str = "/uploads"
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "5"))

    # Encryption key for saved logins (Admin → Logins). Optional; falls back to one derived from JWT_SECRET.
    CREDENTIALS_KEY: str = os.getenv("CREDENTIALS_KEY", "")

    # Dropbox (Reservations roster). Keep these in .env only, never in code.
    DROPBOX_APP_KEY: str = os.getenv("DROPBOX_APP_KEY", "")
    DROPBOX_APP_SECRET: str = os.getenv("DROPBOX_APP_SECRET", "")
    DROPBOX_REFRESH_TOKEN: str = os.getenv("DROPBOX_REFRESH_TOKEN", "")
    DROPBOX_ROOT_NAMESPACE_ID: str = os.getenv("DROPBOX_ROOT_NAMESPACE_ID", "")   # team space root
    ROSTER_DROPBOX_PATH: str = os.getenv(
        "ROSTER_DROPBOX_PATH",
        "/10 - cluster operations/11b. RESERVATIONS-Zubaidah/5 . HR Folder/Reservations Roster/Reservations Master Roster.xlsx",
    )
    ROSTER_PIN: str = os.getenv("ROSTER_PIN", "1234")
    ROSTER_CACHE_SECONDS: int = int(os.getenv("ROSTER_CACHE_SECONDS", "300"))   # re-read Dropbox at most every 5 min

    # Hotel rosters (HR hub → Roster): "folder number=Hotel name=text in the master roster's file name", ";" between hotels.
    # The newest Excel file in the hotel's "7a - roster" folder whose name contains that text is used.
    PROPERTY_ROSTERS: str = os.getenv(
        "PROPERTY_ROSTERS",
        "1=The Vagabond Club=use this;2=The Maxwell Reserve=use this;3=The Serangoon House=use this")

    # HR documents from Dropbox: published SOPs (HR → SOP) and the weekly org charts (the HR sub-folder, "org chart" in the name)
    SOP_DROPBOX_PATH: str = os.getenv(
        "SOP_DROPBOX_PATH", "/10 - cluster operations/10. sop - notices - job aids/1. SOPs_Garcha Group Published on Infotech")
    HR_DOCS_DIR: Path = Path(os.getenv("HR_DOCS_DIR", str(BASE_DIR / "data" / "hr_docs")))   # cached files and page pictures
    HR_DOCS_CACHE_SECONDS: int = int(os.getenv("HR_DOCS_CACHE_SECONDS", "600"))              # re-read the folder every 10 min

    # On-site collateral hub (Operations): pulled from each hotel's marketing folder in the team Dropbox.
    # Hotels as "folder number=Display name", separated by ";". The number is the start of the top-level folder name.
    COLLATERAL_HOTELS: str = os.getenv(
        "COLLATERAL_HOTELS", "1=The Vagabond Club;2=The Maxwell Reserve;3=The Serangoon House")
    COLLATERAL_DIR: Path = Path(os.getenv("COLLATERAL_DIR", str(BASE_DIR / "data" / "collateral")))  # cache + settings
    COLLATERAL_SYNC_MINUTES: int = int(os.getenv("COLLATERAL_SYNC_MINUTES", "30"))   # 0 = only manual refresh
    COLLATERAL_TIMEZONE: str = os.getenv("COLLATERAL_TIMEZONE", "Asia/Singapore")    # when "today" starts/ends

    CORS_ORIGINS: list[str] = _list(os.getenv("CORS_ORIGINS", "*"))
    PORT: int = int(os.getenv("PORT", "1803"))


settings = Settings()