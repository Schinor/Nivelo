"""Rotas da LGPD da empresa (ADR 019). Só o dono: os outros papéis recebem 403, e um id de
outra empresa responde 404 (a sessão é do tenant e a RLS filtra)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.privacidade.api.dependencias import (
    avisos_da_privacidade,
    bucket_da_privacidade,
    fabrica_do_gateway,
    nomes_da_empresa,
    relogio,
)
from app.privacidade.application.casos_de_uso import (
    VALIDADE_DO_LINK_S,
    agendar_exclusao,
    avisar_agendamento,
    cancelar_exclusao,
    link_da_exportacao,
    pedir_exportacao,
)
from app.privacidade.application.portas import AvisosDaPrivacidade, LinkDeLeitura, NomeDaEmpresa
from app.privacidade.domain.exclusao import ExclusaoDaEmpresa, SemExclusaoAgendada
from app.privacidade.domain.exportacao import Exportacao
from app.privacidade.infrastructure.cobranca import CobrancaNoStripe, FabricaDoGateway
from app.privacidade.infrastructure.repositorios import ExclusoesSQL, ExportacoesSQL
from app.shared.api.autenticacao import requer_papel
from app.shared.api.request_id import obter_request_id
from app.shared.api.sessao import sessao_do_tenant
from app.shared.application.contexto import TenantContext
from app.shared.domain.eventos import EventoDeNegocio
from app.shared.domain.relogio import Relogio
from app.shared.infrastructure.outbox import MetadadosDaRequisicao, gravar_na_outbox

router = APIRouter(prefix="/api/empresa", tags=["privacidade"])

R = dict[int | str, dict[str, Any]]
SO_DONO: R = {
    401: {"description": "Sem token ou token inválido"},
    403: {"description": "Token sem empresa ativa, ou papel diferente de dono"},
}
EXPORTACOES_LISTADAS = 5


class ExportacaoOut(BaseModel):
    id: uuid.UUID
    status: str = Field(description="pendente, pronta, expirada ou falhou")
    pedida_em: datetime
    expira_em: datetime | None = None
    tamanho_bytes: int | None = None


class LinkDaExportacaoOut(BaseModel):
    url: str
    expira_em_segundos: int


class ExclusaoIn(BaseModel):
    nome_da_empresa: str = Field(min_length=1, max_length=160, description="O nome da empresa, para confirmar")


class ExclusaoOut(BaseModel):
    pedida_em: datetime
    agendada_para: datetime


def _exportacao_out(e: Exportacao) -> ExportacaoOut:
    return ExportacaoOut(
        id=e.id, status=e.status.value, pedida_em=e.pedida_em, expira_em=e.expira_em, tamanho_bytes=e.tamanho_bytes
    )


def _exclusao_out(e: ExclusaoDaEmpresa) -> ExclusaoOut:
    return ExclusaoOut(pedida_em=e.pedida_em, agendada_para=e.agendada_para)


def _gravar(db: Session, ctx: TenantContext, eventos: list[EventoDeNegocio]) -> None:
    gravar_na_outbox(db, eventos, MetadadosDaRequisicao(ator_papel=ctx.papel, request_id=obter_request_id()))
    db.commit()


# ── Exportação ───────────────────────────────────────────────────────────────


@router.post(
    "/exportacoes",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ExportacaoOut,
    responses={**SO_DONO, 409: {"description": "Já existe uma exportação sendo preparada"}},
)
def pedir_exportacao_dos_dados(
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    agora: Relogio = Depends(relogio),
) -> ExportacaoOut:
    """Pede o ZIP com todos os dados da empresa. Ele é gerado em segundo plano; quem pediu recebe
    um e-mail quando ficar pronto, e o arquivo fica disponível por 24 horas."""
    exportacao = pedir_exportacao(ctx, ExportacoesSQL(db), agora.agora())
    _gravar(db, ctx, exportacao.eventos)
    return _exportacao_out(exportacao)


@router.get("/exportacoes", response_model=list[ExportacaoOut], responses={**SO_DONO})
def listar_exportacoes(
    _ctx: TenantContext = Depends(requer_papel("dono")), db: Session = Depends(sessao_do_tenant)
) -> list[ExportacaoOut]:
    """As últimas exportações pedidas, da mais recente para a mais antiga."""
    return [_exportacao_out(e) for e in ExportacoesSQL(db).recentes(EXPORTACOES_LISTADAS)]


@router.get(
    "/exportacoes/{exportacao_id}/arquivo",
    response_model=LinkDaExportacaoOut,
    responses={**SO_DONO, 404: {"description": "Não existe, é de outra empresa, não ficou pronta ou expirou"}},
)
def baixar_exportacao(
    exportacao_id: uuid.UUID,
    _ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    bucket: LinkDeLeitura = Depends(bucket_da_privacidade),
    agora: Relogio = Depends(relogio),
) -> LinkDaExportacaoOut:
    """Uma URL assinada de 10 minutos para o ZIP. O e-mail nunca leva este link."""
    url = link_da_exportacao(ExportacoesSQL(db), bucket, exportacao_id, agora.agora())
    return LinkDaExportacaoOut(url=url, expira_em_segundos=VALIDADE_DO_LINK_S)


# ── Exclusão da empresa ──────────────────────────────────────────────────────


@router.get(
    "/exclusao",
    response_model=ExclusaoOut,
    responses={**SO_DONO, 404: {"description": "Sem exclusão agendada"}},
)
def ver_exclusao(
    ctx: TenantContext = Depends(requer_papel("dono")), db: Session = Depends(sessao_do_tenant)
) -> ExclusaoOut:
    exclusao = ExclusoesSQL(db, ctx.empresa_id).obter()
    if exclusao is None:
        raise SemExclusaoAgendada
    return _exclusao_out(exclusao)


@router.post(
    "/exclusao",
    status_code=status.HTTP_201_CREATED,
    response_model=ExclusaoOut,
    responses={
        **SO_DONO,
        409: {"description": "A exclusão já está agendada"},
        422: {"description": "O nome digitado não é o da empresa"},
        503: {"description": "O auth-service ou o meio de pagamento não respondeu"},
    },
)
def agendar_exclusao_da_empresa(
    payload: ExclusaoIn,
    background: BackgroundTasks,
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    nomes: NomeDaEmpresa = Depends(nomes_da_empresa),
    gateway: FabricaDoGateway = Depends(fabrica_do_gateway),
    avisos: AvisosDaPrivacidade = Depends(avisos_da_privacidade),
    agora: Relogio = Depends(relogio),
) -> ExclusaoOut:
    """Agenda a exclusão da empresa para daqui a 30 dias. Até lá ela funciona, a assinatura para
    de renovar e qualquer dono pode desistir. Os donos recebem um e-mail."""
    exclusao = agendar_exclusao(
        ctx,
        payload.nome_da_empresa,
        ExclusoesSQL(db, ctx.empresa_id),
        nomes,
        CobrancaNoStripe(db, ctx.empresa_id, gateway),
        agora.agora(),
    )
    _gravar(db, ctx, exclusao.eventos)
    background.add_task(avisar_agendamento, exclusao, avisos)
    return _exclusao_out(exclusao)


@router.delete(
    "/exclusao",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**SO_DONO, 404: {"description": "Sem exclusão agendada"}},
)
def desistir_da_exclusao(
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    gateway: FabricaDoGateway = Depends(fabrica_do_gateway),
) -> Response:
    """Desiste da exclusão agendada; a assinatura volta a renovar."""
    exclusao = cancelar_exclusao(ctx, ExclusoesSQL(db, ctx.empresa_id), CobrancaNoStripe(db, ctx.empresa_id, gateway))
    _gravar(db, ctx, exclusao.eventos)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
