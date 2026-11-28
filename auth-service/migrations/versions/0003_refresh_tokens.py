"""Refresh tokens rotativos (ADR 018)

Revision ID: 0003_refresh_tokens
Revises: 0002_consentimento_marketing
Create Date: 2026-11-28 17:00:00.000000

Uma linha por refresh emitido. O token em claro só existe no cookie do navegador; aqui fica o
SHA-256. A família junta as rotações de um mesmo login: reusar um refresh já usado revoga a
família inteira.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

from app.core.tipos import MomentoUTC, UUIDNativo

revision: str = "0003_refresh_tokens"
down_revision: str | None = "0002_consentimento_marketing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _no_postgres() -> bool:
    dialeto = context.get_context().dialect if context.is_offline_mode() else op.get_bind().dialect
    return dialeto.name == "postgresql"


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column(
            "usuario_id",
            sa.Integer(),
            sa.ForeignKey("usuarios.id", name="fk_refresh_tokens_usuario", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("familia_id", UUIDNativo(), nullable=False),
        # Empresa ativa da sessão; nula para o admin e para quem ainda não tem empresa
        sa.Column(
            "empresa_id",
            UUIDNativo(),
            sa.ForeignKey("empresas.id", name="fk_refresh_tokens_empresa", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column("expira_em", MomentoUTC(), nullable=False),
        sa.Column("usado_em", MomentoUTC(), nullable=True),
        sa.Column("revogado_em", MomentoUTC(), nullable=True),
        sa.Column("criado_em", MomentoUTC(), nullable=False, server_default=sa.func.now()),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_familia", "refresh_tokens", ["familia_id"])
    op.create_index("ix_refresh_tokens_usuario", "refresh_tokens", ["usuario_id"])
    if _no_postgres():
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON refresh_tokens TO nivelo_auth")


def downgrade() -> None:
    op.drop_table("refresh_tokens")
