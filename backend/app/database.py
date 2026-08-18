from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

BACKEND_DIR = Path(__file__).resolve().parent.parent


def resolve_database_url(url: str | None = None) -> str:
    url = url or settings.database_url
    if url.startswith("sqlite:///./"):
        return f"sqlite:///{(BACKEND_DIR / url.removeprefix('sqlite:///./')).resolve()}"
    return url


_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
_engine_kwargs: dict = {}
if settings.database_url.startswith("postgres"):
    _engine_kwargs.update(pool_size=5, max_overflow=10, pool_pre_ping=True)

engine = create_engine(resolve_database_url(), connect_args=_connect_args, **_engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def run_migrations() -> None:
    """Apply pending Alembic migrations (safe to call on every startup)."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()