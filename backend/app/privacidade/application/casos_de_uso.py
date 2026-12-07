"""Casos de uso da privacidade pedidos pela API. Quem chama grava os eventos na outbox e faz o
commit; a geração do arquivo e a exclusão de fato rodam na tarefa de segundo plano."""

from __future__ import annotations

import uuid
from datetime import datetime

from app.privacidade.application.portas import (
    AvisosDaPrivacidade,
    CobrancaDaEmpresa,
    LinkDeLeitura,
    NomeDaEmpresa,
    RepositorioDeExclusoes,
    RepositorioDeExportacoes,
)
from app.privacidade.domain.exclusao import ExclusaoDaEmpresa, SemExclusaoAgendada
from app.privacidade.domain.exportacao import Exportacao, ExportacaoIndisponivel
from app.shared.application.contexto import TenantContext
from app.shared.domain.ids import UsuarioId

VALIDADE_DO_LINK_S = 600


def pedir_exportacao(ctx: TenantContext, exportacoes: RepositorioDeExportacoes, agora: datetime) -> Exportacao:
    exportacao = Exportacao.pedir(ctx.empresa_id, UsuarioId(ctx.usuario_id), agora, exportacoes.ha_pendente())
    exportacoes.salvar(exportacao)
    return exportacao


def link_da_exportacao(
    exportacoes: RepositorioDeExportacoes, bucket: LinkDeLeitura, exportacao_id: uuid.UUID, agora: datetime
) -> str:
    """URL assinada de poucos minutos. A sessão é do tenant: id de outra empresa não aparece."""
    exportacao = exportacoes.obter(exportacao_id)
    if exportacao is None:
        raise ExportacaoIndisponivel
    return bucket.url_para_ler(exportacao.exigir_disponivel(agora), VALIDADE_DO_LINK_S)


def agendar_exclusao(
    ctx: TenantContext,
    nome_digitado: str,
    exclusoes: RepositorioDeExclusoes,
    nomes: NomeDaEmpresa,
    cobranca: CobrancaDaEmpresa,
    agora: datetime,
) -> ExclusaoDaEmpresa:
    ja = exclusoes.obter() is not None
    exclusao = ExclusaoDaEmpresa.agendar(
        ctx.empresa_id,
        UsuarioId(ctx.usuario_id),
        nome_digitado,
        "" if ja else nomes.da_empresa_ativa(ctx),
        agora,
        ja_agendada=ja,
    )
    # A assinatura para de renovar já; se o dono desistir, volta ao normal
    cobranca.cancelar_no_fim_do_periodo(True)
    exclusoes.adicionar(exclusao)
    return exclusao


def avisar_agendamento(exclusao: ExclusaoDaEmpresa, avisos: AvisosDaPrivacidade) -> None:
    """Depois do commit: os donos ficam sabendo (se não foi um deles, alguém desiste a tempo)."""
    avisos.exclusao_agendada(exclusao.empresa_id, exclusao.dia)


def cancelar_exclusao(
    ctx: TenantContext, exclusoes: RepositorioDeExclusoes, cobranca: CobrancaDaEmpresa
) -> ExclusaoDaEmpresa:
    exclusao = exclusoes.obter()
    if exclusao is None:
        raise SemExclusaoAgendada
    exclusao.cancelar(UsuarioId(ctx.usuario_id))
    cobranca.cancelar_no_fim_do_periodo(False)
    exclusoes.remover(exclusao)
    return exclusao
