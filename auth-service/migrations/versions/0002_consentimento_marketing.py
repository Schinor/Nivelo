"""Consentimento de marketing (LGPD) em usuarios

Revision ID: 0002_consentimento_marketing
Revises: 0001_baseline_postgres
Create Date: 2026-11-28 15:00:00.000000

- `aceita_marketing`: opt-in, falso por padrão (a caixa do cadastro nasce desmarcada);
- `consentimento_em`: quando a pessoa decidiu pela última vez (aceitou ou recusou);
- `consentimento_versao`: a versão do texto que ela viu (`CONSENTIMENTO_VERSAO`).

Nenhum contato vai para o Brevo nesta fase (ADR 014): os campos só registram a decisão.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.tipos import MomentoUTC

revision: str = "0002_consentimento_marketing"
down_revision: str | None = "0001_baseline_postgres"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("aceita_marketing", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("usuarios", sa.Column("consentimento_em", MomentoUTC(), nullable=True))
    op.add_column("usuarios", sa.Column("consentimento_versao", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("usuarios", "consentimento_versao")
    op.drop_column("usuarios", "consentimento_em")
    op.drop_column("usuarios", "aceita_marketing")
