"""Exportações e exclusões agendadas da LGPD (Fase 19, ADR 019)

Revision ID: 0003_privacidade
Revises: 0002_logos_de_empresa
Create Date: 2026-12-04 12:00:00.000000

- `exportacoes`: o pedido de exportação dos dados, o arquivo no Garage e quando ele expira. Um
  índice único parcial deixa só uma pendente por empresa.
- `exclusoes_de_empresa`: a exclusão agendada (30 dias), uma por empresa.

As duas têm `empresa_id` e recebem a RLS como as outras do schema `api` (ADR 016). A tarefa da
LGPD lista o que fazer com a `nivelo_api_sistema` e faz o trabalho na sessão do tenant.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

from app.shared.infrastructure.tipos import MomentoUTC, UUIDNativo

revision: str = "0003_privacidade"
down_revision: str | None = "0002_logos_de_empresa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLITICA = "empresa_id = current_setting('app.empresa_id')::uuid"
TABELAS = ("exportacoes", "exclusoes_de_empresa")


def _no_postgres() -> bool:
    dialeto = context.get_context().dialect if context.is_offline_mode() else op.get_bind().dialect
    return dialeto.name == "postgresql"


def upgrade() -> None:
    op.create_table(
        "exportacoes",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("pedida_por", sa.Integer(), nullable=False),
        sa.Column("pedida_em", MomentoUTC(), nullable=False, server_default=sa.func.now()),
        sa.Column("gerada_em", MomentoUTC(), nullable=True),
        sa.Column("expira_em", MomentoUTC(), nullable=True),
        sa.Column("object_key", sa.String(255), nullable=True),
        sa.Column("tamanho_bytes", sa.BigInteger(), nullable=True),
        sa.UniqueConstraint("object_key", name="uq_exportacoes_object_key"),
        sa.CheckConstraint("status IN ('pendente', 'pronta', 'expirada', 'falhou')", name="ck_exportacoes_status"),
    )
    pendente = sa.text("status = 'pendente'")
    op.create_index(
        "uq_exportacoes_uma_pendente",
        "exportacoes",
        ["empresa_id"],
        unique=True,
        postgresql_where=pendente,
        sqlite_where=pendente,
    )
    op.create_table(
        "exclusoes_de_empresa",
        sa.Column("empresa_id", UUIDNativo(), primary_key=True),
        sa.Column("pedida_por", sa.Integer(), nullable=False),
        sa.Column("pedida_em", MomentoUTC(), nullable=False),
        sa.Column("agendada_para", MomentoUTC(), nullable=False),
    )
    op.create_index("ix_exclusoes_de_empresa_agendada_para", "exclusoes_de_empresa", ["agendada_para"])
    if _no_postgres():
        for tabela in TABELAS:
            op.execute(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY tenant_isolamento ON {tabela} USING ({POLITICA}) WITH CHECK ({POLITICA})")
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabela} TO nivelo_api")
            op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabela} TO nivelo_api_sistema")


def downgrade() -> None:
    op.drop_table("exclusoes_de_empresa")  # os índices e a política saem junto com a tabela
    op.drop_table("exportacoes")
