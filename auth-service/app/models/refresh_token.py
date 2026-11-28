"""Refresh token rotativo (ADR 018). O banco guarda só o SHA-256 do token."""

import uuid
from datetime import datetime

from sqlalchemy import CHAR, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ids import uuid7
from app.core.tipos import MomentoUTC, UUIDNativo
from app.models.empresa import _agora


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(UUIDNativo(), primary_key=True, default=uuid7)
    usuario_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("usuarios.id", name="fk_refresh_tokens_usuario", ondelete="CASCADE"), nullable=False
    )
    familia_id: Mapped[uuid.UUID] = mapped_column(UUIDNativo(), nullable=False, index=True)
    empresa_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDNativo(), ForeignKey("empresas.id", name="fk_refresh_tokens_empresa", ondelete="CASCADE"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    expira_em: Mapped[datetime] = mapped_column(MomentoUTC(), nullable=False)
    usado_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    revogado_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(MomentoUTC(), nullable=False, default=_agora)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
