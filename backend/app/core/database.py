"""Engines e sessões da API (ADR 016).

- `engine` conecta com a role `nivelo_api`, sujeita à RLS. Toda sessão aberta por aqui leva o
  tenant ao banco (`set_config('app.empresa_id', ..., true)`, ver shared/infrastructure/tenancy.py).
- `engine_sistema` conecta com a role `nivelo_api_sistema` (BYPASSRLS). A sessão só usa esse
  engine dentro de um `sem_tenant(...)`; o relay da outbox abre sessões direto nele.
"""

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings
from app.shared.infrastructure.tenancy import CHAVE_MOTOR_DO_SISTEMA, SessaoDaApi

SCHEMA = "api"


def criar_engine(url: str) -> Engine:
    opcoes: dict[str, Any] = {"pool_recycle": 3600, "pool_pre_ping": True}
    if url.startswith("postgresql"):
        # O schema da API, mesmo que a role não tenha o search_path configurado no banco
        opcoes["connect_args"] = {"options": f"-c search_path={SCHEMA}"}
    return create_engine(url, **opcoes)


engine = criar_engine(settings.DATABASE_URL)
engine_sistema = criar_engine(settings.DATABASE_URL_SISTEMA) if settings.DATABASE_URL_SISTEMA else engine

SessionLocal = sessionmaker(
    class_=SessaoDaApi,
    autocommit=False,
    autoflush=False,
    bind=engine,
    info={CHAVE_MOTOR_DO_SISTEMA: engine_sistema},
)

# Sessões que nascem sem tenant e leem tabelas sem empresa (relay da outbox)
SessaoDoSistema = sessionmaker(autocommit=False, autoflush=False, bind=engine_sistema)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
