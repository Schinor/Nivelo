from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# No PostgreSQL a identidade mora no schema `auth`, acessado só pela role nivelo_auth (ADR 016)
SCHEMA = "auth"

_opcoes: dict[str, Any] = {"pool_recycle": 3600, "pool_pre_ping": True}
if settings.DATABASE_URL.startswith("postgresql"):
    _opcoes["connect_args"] = {"options": f"-c search_path={SCHEMA}"}

engine = create_engine(settings.DATABASE_URL, **_opcoes)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
