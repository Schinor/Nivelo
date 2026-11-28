"""Tipos de coluna do auth-service, usados pelas migrações e pelos modelos (docs/adr/016)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Enum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as UUID_DO_POSTGRES
from sqlalchemy.engine import Dialect
from sqlalchemy.types import CHAR, DateTime, TypeDecorator, TypeEngine


class UUIDNativo(TypeDecorator[uuid.UUID]):
    """UUID nativo no PostgreSQL; CHAR(36) nos demais bancos (SQLite dos testes).

    Na aplicação o valor é sempre `uuid.UUID`; no banco, o tipo `uuid` ou o texto canônico.
    """

    impl = CHAR(36)
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(UUID_DO_POSTGRES(as_uuid=False))
        return dialect.type_descriptor(CHAR(36))

    def process_bind_param(self, value: Any, dialect: Dialect) -> str | None:
        if value is None:
            return None
        return str(value if isinstance(value, uuid.UUID) else uuid.UUID(str(value)))

    def process_result_value(self, value: Any, dialect: Dialect) -> uuid.UUID | None:
        if value is None:
            return None
        return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


class MomentoUTC(TypeDecorator[datetime]):
    """`TIMESTAMPTZ` no PostgreSQL; `DATETIME` nos demais bancos.

    A aplicação continua trabalhando com UTC sem fuso: um valor com fuso é convertido para UTC
    antes de gravar, e a leitura devolve UTC sem fuso (como o DATETIME fazia).
    """

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[Any]:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(DateTime(timezone=True))
        return dialect.type_descriptor(DateTime())

    def process_bind_param(self, value: Any, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        momento: datetime = value
        utc = momento.astimezone(UTC) if momento.tzinfo else momento.replace(tzinfo=UTC)
        return utc if dialect.name == "postgresql" else utc.replace(tzinfo=None)

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        momento: datetime = value
        return momento.astimezone(UTC).replace(tzinfo=None) if momento.tzinfo else momento


def escolha(*valores: str, name: str) -> Enum:
    """Lista fechada de valores: `VARCHAR` com `CHECK` (não o `ENUM` nativo do banco)."""
    return Enum(*valores, name=name, native_enum=False, create_constraint=True, length=max(len(v) for v in valores))


def jsonb() -> TypeEngine[Any]:
    """`JSONB` no PostgreSQL; `JSON` nos demais bancos."""
    return JSON().with_variant(JSONB(), "postgresql")  # type: ignore[no-untyped-call]
