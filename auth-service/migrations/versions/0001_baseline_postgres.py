"""Linha de base no PostgreSQL: identidade do Nivelo no schema `auth`

Revision ID: 0001_baseline_postgres
Revises:
Create Date: 2026-11-30 09:00:00.000000

Reproduz o esquema que as revisões 001 a 008 deixavam no banco anterior (o histórico fica no git),
com os tipos do ADR 016: UUID nativo, TIMESTAMPTZ, VARCHAR com CHECK no lugar de ENUM e o
e-mail único sem distinguir maiúsculas (`lower(email)`). A produção começa limpa (Fase 15).

No PostgreSQL as tabelas nascem no schema `auth` (o `env.py` fixa o `search_path`) e só a
role `nivelo_auth` recebe DML nelas. A API não tem GRANT neste schema.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import context, op

from app.core.tipos import MomentoUTC, UUIDNativo, escolha

revision: str = "0001_baseline_postgres"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PAPEIS_DO_VINCULO = ("dono", "encarregado", "cliente")
PAPEIS_DO_CONVITE = ("encarregado", "cliente")
TABELAS = ("usuarios", "empresas", "vinculos", "convites", "reset_tokens")


def _no_postgres() -> bool:
    dialeto = context.get_context().dialect if context.is_offline_mode() else op.get_bind().dialect
    return dialeto.name == "postgresql"


def _momento(nome: str, nullable: bool = False, agora: bool = True) -> sa.Column[Any]:
    return sa.Column(nome, MomentoUTC(), nullable=nullable, server_default=sa.func.now() if agora else None)


def upgrade() -> None:
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("nome", sa.String(100), nullable=False),
        sa.Column("email", sa.String(150), nullable=False),
        sa.Column("senha_hash", sa.String(255), nullable=False),
        _momento("criado_em"),
        sa.Column("admin_plataforma", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("uq_usuarios_email_lower", "usuarios", [sa.text("lower(email)")], unique=True)

    op.create_table(
        "empresas",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("tipo_pessoa", escolha("PF", "PJ", name="tipo_pessoa"), nullable=False),
        # CPF ou CNPJ só com dígitos; opcional, mas único quando informado
        sa.Column("documento", sa.String(18), nullable=True),
        _momento("criado_em"),
        sa.UniqueConstraint("documento", name="uq_empresas_documento"),
    )

    op.create_table(
        "vinculos",
        sa.Column(
            "usuario_id",
            sa.Integer(),
            sa.ForeignKey("usuarios.id", name="fk_vinculos_usuario", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "empresa_id",
            UUIDNativo(),
            sa.ForeignKey("empresas.id", name="fk_vinculos_empresa", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("papel", escolha(*PAPEIS_DO_VINCULO, name="papel_vinculo"), nullable=False),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
        _momento("criado_em"),
    )
    op.create_index("ix_vinculos_empresa_papel", "vinculos", ["empresa_id", "papel"])

    op.create_table(
        "convites",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column(
            "empresa_id",
            UUIDNativo(),
            sa.ForeignKey("empresas.id", name="fk_convites_empresa", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(150), nullable=False),
        sa.Column("papel", escolha(*PAPEIS_DO_CONVITE, name="papel_convite"), nullable=False),
        # Obra da API: sem FK entre serviços
        sa.Column("obra_id", UUIDNativo(), nullable=True),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        _momento("expira_em", agora=False),
        _momento("usado_em", nullable=True, agora=False),
        sa.Column(
            "criado_por", sa.Integer(), sa.ForeignKey("usuarios.id", name="fk_convites_criado_por"), nullable=False
        ),
        _momento("criado_em"),
        sa.UniqueConstraint("token_hash", name="uq_convites_token_hash"),
    )
    op.create_index("ix_convites_empresa_email", "convites", ["empresa_id", "email"])

    op.create_table(
        "reset_tokens",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("token_hash", sa.CHAR(64), nullable=False),
        sa.Column(
            "usuario_id",
            sa.Integer(),
            sa.ForeignKey("usuarios.id", name="fk_reset_tokens_usuario", ondelete="CASCADE"),
            nullable=False,
        ),
        _momento("criado_em"),
        _momento("expira_em", agora=False),
        sa.Column("usado", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("token_hash", name="uq_reset_tokens_token_hash"),
    )
    op.create_index("ix_reset_tokens_usuario_criado", "reset_tokens", ["usuario_id", "criado_em"])

    if _no_postgres():
        # Só o auth-service lê e grava a identidade (ADR 016). A API não tem GRANT aqui.
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join(TABELAS)} TO nivelo_auth")
        op.execute("GRANT USAGE, SELECT ON SEQUENCE usuarios_id_seq, reset_tokens_id_seq TO nivelo_auth")


def downgrade() -> None:
    for tabela in reversed(TABELAS):
        op.drop_table(tabela)
