"""Logo da empresa no relatório RDO (Fase 18)

Revision ID: 0002_logos_de_empresa
Revises: 0001_baseline_postgres
Create Date: 2026-12-01 10:00:00.000000

Um logo por empresa; o banco guarda só a chave do objeto no Garage. A tabela tem `empresa_id`,
então recebe a RLS como as outras do schema `api` (ADR 016): `ENABLE` e `FORCE` e a política
`tenant_isolamento`. A `nivelo_api` tem DML; a `nivelo_api_sistema` também, como em todas.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

from app.shared.infrastructure.tipos import MomentoUTC, UUIDNativo

revision: str = "0002_logos_de_empresa"
down_revision: str | None = "0001_baseline_postgres"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLITICA = "empresa_id = current_setting('app.empresa_id')::uuid"


def _no_postgres() -> bool:
    dialeto = context.get_context().dialect if context.is_offline_mode() else op.get_bind().dialect
    return dialeto.name == "postgresql"


def upgrade() -> None:
    op.create_table(
        "logos_de_empresa",
        sa.Column("empresa_id", UUIDNativo(), primary_key=True),
        sa.Column("object_key", sa.String(255), nullable=False),
        sa.Column("tamanho_bytes", sa.Integer(), nullable=False),
        sa.Column("enviado_por", sa.Integer(), nullable=False),
        sa.Column("atualizado_em", MomentoUTC(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("object_key", name="uq_logos_de_empresa_object_key"),
        sa.CheckConstraint("tamanho_bytes > 0", name="ck_logos_de_empresa_tamanho"),
    )
    if _no_postgres():
        op.execute("ALTER TABLE logos_de_empresa ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE logos_de_empresa FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolamento ON logos_de_empresa USING ({POLITICA}) WITH CHECK ({POLITICA})")
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON logos_de_empresa TO nivelo_api")
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON logos_de_empresa TO nivelo_api_sistema")


def downgrade() -> None:
    op.drop_table("logos_de_empresa")  # a política sai junto com a tabela
