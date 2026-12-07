"""Aceite dos termos de uso e da política de privacidade em usuarios (ADR 019)

Revision ID: 0004_aceite_dos_termos
Revises: 0003_refresh_tokens
Create Date: 2026-12-04 09:00:00.000000

- `termos_aceitos_em`: quando a pessoa aceitou (no cadastro ou ao criar a conta por convite);
- `termos_versao`: a versão do texto que ela viu (`TERMOS_VERSAO`).

As contas de antes da Fase 19 ficam com os dois nulos.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tipos import MomentoUTC

revision: str = "0004_aceite_dos_termos"
down_revision: str | None = "0003_refresh_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("termos_aceitos_em", MomentoUTC(), nullable=True))
    op.add_column("usuarios", sa.Column("termos_versao", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("usuarios", "termos_versao")
    op.drop_column("usuarios", "termos_aceitos_em")
