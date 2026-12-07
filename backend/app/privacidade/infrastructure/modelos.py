"""Tabelas da privacidade (migração 0003). As duas têm `empresa_id`, RLS e FORCE (ADR 016)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.infrastructure.tenancy import TemEmpresa
from app.shared.infrastructure.tipos import MomentoUTC, UUIDNativo

_PENDENTE = text("status = 'pendente'")


class ExportacaoModel(TemEmpresa, Base):
    __tablename__ = "exportacoes"
    __table_args__ = (
        UniqueConstraint("object_key", name="uq_exportacoes_object_key"),
        CheckConstraint("status IN ('pendente', 'pronta', 'expirada', 'falhou')", name="ck_exportacoes_status"),
        # Uma pendente por empresa: duas abas pedindo juntas não geram dois arquivos
        Index(
            "uq_exportacoes_uma_pendente",
            "empresa_id",
            unique=True,
            postgresql_where=_PENDENTE,
            sqlite_where=_PENDENTE,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDNativo(), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    pedida_por: Mapped[int] = mapped_column(Integer, nullable=False)
    pedida_em: Mapped[datetime] = mapped_column(MomentoUTC(), nullable=False, server_default=func.now())
    gerada_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    expira_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    object_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tamanho_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class ExclusaoDaEmpresaModel(TemEmpresa, Base):
    """A exclusão agendada. Uma por empresa; some quando o dono desiste ou quando ela acontece."""

    __tablename__ = "exclusoes_de_empresa"

    empresa_id: Mapped[uuid.UUID] = mapped_column(UUIDNativo(), primary_key=True)
    pedida_por: Mapped[int] = mapped_column(Integer, nullable=False)
    pedida_em: Mapped[datetime] = mapped_column(MomentoUTC(), nullable=False)
    agendada_para: Mapped[datetime] = mapped_column(MomentoUTC(), nullable=False, index=True)
