"""Linha de base no PostgreSQL: domínio do Nivelo no schema `api`, com RLS

Revision ID: 0001_baseline_postgres
Revises:
Create Date: 2026-11-30 09:00:00.000000

Reproduz o esquema que as revisões api_001 a api_004 deixavam no banco anterior (o histórico fica
no git), com os tipos do ADR 016: UUID nativo, JSONB, TIMESTAMPTZ e VARCHAR com CHECK no
lugar de ENUM. As decisões do ADR 010 continuam: `empresa_id` em toda tabela de domínio, FK
composta `(empresa_id, id)` para o pai, sem FK para o auth-service e soft delete na obra.

Só no PostgreSQL (ADR 016):
- toda tabela com `empresa_id` tem `ENABLE` e `FORCE ROW LEVEL SECURITY` e a política
  `tenant_isolamento`, que compara com `current_setting('app.empresa_id')`. Sem tenant
  definido, a consulta falha em vez de devolver tudo;
- a role `nivelo_api` tem DML nas tabelas de domínio e em `perfis`, só `INSERT` na `outbox` e
  nada em `stripe_eventos`; a `nivelo_api_sistema` (`BYPASSRLS`) lê e grava tudo.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import context, op

from app.shared.infrastructure.tipos import MomentoUTC, UUIDNativo, escolha, jsonb

revision: str = "0001_baseline_postgres"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS_DE_OCORRENCIA = ("chuva", "falta_de_material", "pedido_do_cliente", "acidente", "outro")

# Tabelas com empresa_id: recebem a RLS
TABELAS_DO_TENANT = (
    "obras",
    "obra_membros",
    "diarios",
    "ocorrencias",
    "diario_fotos",
    "diario_revisoes",
    "comentarios",
    "assinaturas",
)
TABELAS_SEM_TENANT = ("perfis", "stripe_eventos", "outbox")

POLITICA = "empresa_id = current_setting('app.empresa_id')::uuid"


def _no_postgres() -> bool:
    dialeto = context.get_context().dialect if context.is_offline_mode() else op.get_bind().dialect
    return dialeto.name == "postgresql"


def _momento(nome: str = "criado_em", nullable: bool = False, agora: bool = True) -> sa.Column[Any]:
    return sa.Column(nome, MomentoUTC(), nullable=nullable, server_default=sa.func.now() if agora else None)


def _fk_tenant(pai: str, coluna: str, nome: str, ondelete: str | None = None) -> sa.ForeignKeyConstraint:
    """FK composta (empresa_id, <coluna>) → <pai>(empresa_id, id)."""
    return sa.ForeignKeyConstraint(
        ["empresa_id", coluna], [f"{pai}.empresa_id", f"{pai}.id"], name=nome, ondelete=ondelete
    )


def upgrade() -> None:
    # ── Perfil do usuário (sem empresa: o usuário é global) ───────────────────
    op.create_table(
        "perfis",
        sa.Column("usuario_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("bio", sa.String(280), nullable=True),
        sa.Column("foto_key", sa.String(255), nullable=True),
        sa.Column("foto_bytes", sa.Integer(), nullable=True),
        _momento("atualizado_em"),
    )

    # ── Gestão de Obras ───────────────────────────────────────────────────────
    op.create_table(
        "obras",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("logradouro", sa.String(200), nullable=False),
        sa.Column("cidade", sa.String(120), nullable=False),
        sa.Column("uf", sa.CHAR(2), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=True),
        sa.Column("cliente_nome", sa.String(160), nullable=False),
        sa.Column("data_inicio", sa.Date(), nullable=False),
        sa.Column("previsao_termino", sa.Date(), nullable=False),
        sa.Column(
            "status",
            escolha("ativa", "pausada", "concluida", name="status_obra"),
            nullable=False,
            server_default="ativa",
        ),
        sa.Column("versao", sa.Integer(), nullable=False, server_default="1"),
        _momento("removida_em", nullable=True, agora=False),
        sa.Column("criado_por", sa.Integer(), nullable=False),
        _momento(),
        _momento("atualizado_em"),
        sa.UniqueConstraint("empresa_id", "id", name="uq_obras_empresa_id"),
        sa.CheckConstraint("previsao_termino >= data_inicio", name="ck_obras_periodo"),
    )
    op.create_index("ix_obras_empresa_status", "obras", ["empresa_id", "status"])

    op.create_table(
        "obra_membros",
        sa.Column("obra_id", UUIDNativo(), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("papel", escolha("encarregado", "cliente", name="papel_membro"), nullable=False),
        _momento("adicionado_em"),
        _fk_tenant("obras", "obra_id", "fk_obra_membros_obra", ondelete="CASCADE"),
    )
    op.create_index("ix_obra_membros_empresa_usuario", "obra_membros", ["empresa_id", "usuario_id"])

    op.create_table(
        "diarios",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("obra_id", UUIDNativo(), nullable=False),
        sa.Column("data", sa.Date(), nullable=False),
        sa.Column("clima_manha", sa.String(20), nullable=True),
        sa.Column("clima_tarde", sa.String(20), nullable=True),
        sa.Column(
            "condicao",
            escolha("praticavel", "impraticavel", name="condicao_trabalho"),
            nullable=False,
            server_default="praticavel",
        ),
        sa.Column("atividades", sa.Text(), nullable=True),
        sa.Column("efetivo", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("observacoes", sa.Text(), nullable=True),
        sa.Column(
            "status", escolha("rascunho", "publicado", name="status_diario"), nullable=False, server_default="rascunho"
        ),
        sa.Column("autor_id", sa.Integer(), nullable=False),
        sa.Column("versao", sa.Integer(), nullable=False, server_default="1"),
        _momento("publicado_em", nullable=True, agora=False),
        _momento(),
        _momento("atualizado_em"),
        sa.UniqueConstraint("obra_id", "data", name="uq_diarios_obra_data"),
        sa.UniqueConstraint("empresa_id", "id", name="uq_diarios_empresa_id"),
        sa.CheckConstraint("efetivo >= 0", name="ck_diarios_efetivo"),
        # Obra tem soft delete: o diário nunca perde a obra por cascata
        _fk_tenant("obras", "obra_id", "fk_diarios_obra"),
    )
    op.create_index("ix_diarios_empresa_obra_data", "diarios", ["empresa_id", "obra_id", "data"])

    op.create_table(
        "ocorrencias",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("diario_id", UUIDNativo(), nullable=False),
        sa.Column("tipo", escolha(*TIPOS_DE_OCORRENCIA, name="tipo_ocorrencia"), nullable=False),
        sa.Column("descricao", sa.Text(), nullable=False),
        sa.Column("impacto_prazo_dias", sa.Integer(), nullable=True),
        _momento(),
        _fk_tenant("diarios", "diario_id", "fk_ocorrencias_diario", ondelete="CASCADE"),
    )

    op.create_table(
        "diario_fotos",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("diario_id", UUIDNativo(), nullable=False),
        sa.Column("object_key", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(50), nullable=False),
        sa.Column("tamanho_bytes", sa.Integer(), nullable=False),
        sa.Column("legenda", sa.String(280), nullable=True),
        sa.Column("enviado_por", sa.Integer(), nullable=False),
        _momento(),
        # A foto entrou depois de o diário ser publicado (gravado no anexo, não deduzido das datas)
        sa.Column("apos_publicacao", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("object_key", name="uq_diario_fotos_object_key"),
        # Só rascunho pode ser apagado; a aplicação remove os objetos do bucket antes
        _fk_tenant("diarios", "diario_id", "fk_diario_fotos_diario", ondelete="CASCADE"),
    )

    op.create_table(
        "diario_revisoes",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("diario_id", UUIDNativo(), nullable=False),
        sa.Column("versao_anterior", sa.Integer(), nullable=False),
        sa.Column("snapshot", jsonb(), nullable=False),
        sa.Column("motivo", sa.String(500), nullable=False),
        sa.Column("autor_id", sa.Integer(), nullable=False),
        _momento(),
        # Sem cascata: a revisão é prova e só existe em diário publicado, que não se apaga
        _fk_tenant("diarios", "diario_id", "fk_diario_revisoes_diario"),
    )

    op.create_table(
        "comentarios",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("empresa_id", UUIDNativo(), nullable=False),
        sa.Column("diario_id", UUIDNativo(), nullable=False),
        sa.Column("autor_id", sa.Integer(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=False),
        _momento(),
        _fk_tenant("diarios", "diario_id", "fk_comentarios_diario"),
    )

    # ── Assinaturas ───────────────────────────────────────────────────────────
    op.create_table(
        "assinaturas",
        sa.Column("empresa_id", UUIDNativo(), primary_key=True),
        sa.Column("plano", escolha("free", "pro", "construtora", name="plano"), nullable=False, server_default="free"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("stripe_customer_id", sa.String(255), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(255), nullable=True),
        sa.Column("stripe_price_id", sa.String(255), nullable=True),
        sa.Column("valor_mensal_centavos", sa.Integer(), nullable=False, server_default="0"),
        _momento("periodo_fim", nullable=True, agora=False),
        sa.Column("cancelar_no_fim", sa.Boolean(), nullable=False, server_default=sa.false()),
        _momento("atualizado_em"),
        sa.UniqueConstraint("stripe_customer_id", name="uq_assinaturas_customer"),
        sa.UniqueConstraint("stripe_subscription_id", name="uq_assinaturas_subscription"),
    )

    op.create_table(
        "stripe_eventos",
        sa.Column("event_id", sa.String(255), primary_key=True),
        sa.Column("tipo", sa.String(100), nullable=False),
        _momento("recebido_em"),
        _momento("processado_em", nullable=True, agora=False),
        sa.Column("erro", sa.Text(), nullable=True),
    )

    # ── Infraestrutura: outbox dos eventos de domínio (ADR 003 e 012) ─────────
    op.create_table(
        "outbox",
        sa.Column("id", UUIDNativo(), primary_key=True),
        sa.Column("tipo", sa.String(100), nullable=False),
        sa.Column("payload", jsonb(), nullable=False),
        _momento("ocorrido_em", agora=False),
        _momento("publicado_em", nullable=True, agora=False),
        sa.Column("tentativas", sa.Integer(), nullable=False, server_default="0"),
        # Depois de uma falha, a linha só volta a ser lida a partir daqui (backoff, ADR 012)
        _momento("proxima_tentativa_em", nullable=True, agora=False),
        sa.Column("ultimo_erro", sa.String(500), nullable=True),
    )
    op.create_index("ix_outbox_pendentes", "outbox", ["publicado_em", "ocorrido_em"])

    if _no_postgres():
        _seguranca_no_postgres()


def _seguranca_no_postgres() -> None:
    """RLS e GRANTs (ADR 016). A role dona (nivelo_migracao) também fica sujeita, pelo FORCE."""
    for tabela in TABELAS_DO_TENANT:
        op.execute(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabela} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolamento ON {tabela} USING ({POLITICA}) WITH CHECK ({POLITICA})")

    # Requisições da API: DML no domínio e nos perfis, só INSERT na outbox, nada em stripe_eventos
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {', '.join((*TABELAS_DO_TENANT, 'perfis'))} TO nivelo_api")
    op.execute("GRANT INSERT ON outbox TO nivelo_api")
    # Painel admin, webhook do Stripe, relay da outbox e auditoria do 404 (BYPASSRLS)
    todas = ", ".join((*TABELAS_DO_TENANT, *TABELAS_SEM_TENANT))
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {todas} TO nivelo_api_sistema")


def downgrade() -> None:
    # Ordem inversa das dependências; índices e políticas saem junto com as tabelas
    for tabela in (
        "outbox",
        "stripe_eventos",
        "assinaturas",
        "comentarios",
        "diario_revisoes",
        "diario_fotos",
        "ocorrencias",
        "diarios",
        "obra_membros",
        "obras",
        "perfis",
    ):
        op.drop_table(tabela)
