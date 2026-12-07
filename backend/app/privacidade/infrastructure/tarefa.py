"""Tarefa de segundo plano da LGPD (ADR 019): uma task asyncio na API, ao lado do relay.

A cada ciclo: gera as exportações pendentes, apaga as vencidas e executa as exclusões que
chegaram à data. A sessão do sistema (BYPASSRLS) só lista ids e datas; cada trabalho roda numa
sessão presa ao tenant da empresa, sob a RLS, com a linha travada (`FOR UPDATE SKIP LOCKED`).
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Protocol

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.privacidade.domain.exportacao import VALIDADE, Exportacao, StatusDaExportacao
from app.privacidade.infrastructure.bucket import BucketDaPrivacidade
from app.privacidade.infrastructure.cobranca import CobrancaNoStripe, FabricaDoGateway
from app.privacidade.infrastructure.dados_da_empresa import montar_zip, purgar
from app.privacidade.infrastructure.modelos import ExclusaoDaEmpresaModel, ExportacaoModel
from app.privacidade.infrastructure.repositorios import ExclusoesSQL, ExportacoesSQL
from app.shared.domain.ids import EmpresaId
from app.shared.infrastructure.outbox import MetadadosDaRequisicao, gravar_na_outbox
from app.shared.infrastructure.tenancy import definir_tenant, sem_tenant

logger = logging.getLogger("nivelo.api.privacidade")

INTERVALO_PADRAO_S = 60.0
MOTIVO = "tarefa da LGPD: só lista ids e datas; o trabalho roda na sessão do tenant"
_META = MetadadosDaRequisicao(ator_papel="dono")


class AuthDaTarefa(Protocol):
    def exportacao_pronta(self, usuario_id: int, empresa_id: EmpresaId, horas: int) -> None: ...

    def excluir_empresa(self, empresa_id: EmpresaId) -> None: ...


class NomesDaTarefa(Protocol):
    def de(self, empresa_id: EmpresaId, usuario_id: int) -> dict[int, str]: ...


def _agora() -> datetime:
    return datetime.now(UTC)


class TarefaDaPrivacidade:
    def __init__(
        self,
        sessao_do_sistema: Callable[[], Session],
        sessao_da_api: Callable[[], Session],
        bucket: BucketDaPrivacidade,
        auth: AuthDaTarefa,
        nomes: NomesDaTarefa,
        gateway: FabricaDoGateway,
        relogio: Callable[[], datetime] = _agora,
    ) -> None:
        self._sistema = sessao_do_sistema
        self._api = sessao_da_api
        self._bucket = bucket
        self._auth = auth
        self._nomes = nomes
        self._gateway = gateway
        self._agora = relogio

    # ── listagem (sem tenant) ──

    def _listar(self, consulta: Select[tuple[uuid.UUID, uuid.UUID]]) -> list[tuple[uuid.UUID, uuid.UUID]]:
        with self._sistema() as session, sem_tenant(session, MOTIVO):
            return [(a, b) for a, b in session.execute(consulta)]

    def _sessao_do_tenant(self, empresa_id: uuid.UUID) -> Session:
        session = self._api()
        definir_tenant(session, empresa_id)
        return session

    # ── ciclo ──

    def ciclo(self) -> None:
        """Cada item é independente: a falha de um fica no log e não para os outros."""
        agora = self._agora()
        pendentes = self._listar(
            select(ExportacaoModel.id, ExportacaoModel.empresa_id).where(
                ExportacaoModel.status == StatusDaExportacao.PENDENTE.value
            )
        )
        vencidas = self._listar(
            select(ExportacaoModel.id, ExportacaoModel.empresa_id).where(
                ExportacaoModel.status == StatusDaExportacao.PRONTA.value, ExportacaoModel.expira_em <= agora
            )
        )
        exclusoes = self._listar(
            select(ExclusaoDaEmpresaModel.empresa_id, ExclusaoDaEmpresaModel.empresa_id).where(
                ExclusaoDaEmpresaModel.agendada_para <= agora
            )
        )  # a coluna repetida só mantém o formato (id, empresa) das outras listas
        for exportacao_id, empresa_id in pendentes:
            self._protegido("gerar a exportação", exportacao_id, partial(self.gerar, exportacao_id, empresa_id))
        for exportacao_id, empresa_id in vencidas:
            self._protegido("expirar", exportacao_id, partial(self.expirar, exportacao_id, empresa_id))
        for empresa_id, _ in exclusoes:
            self._protegido("excluir a empresa", empresa_id, partial(self.excluir, empresa_id))

    @staticmethod
    def _protegido(o_que: str, alvo: uuid.UUID, trabalho: Callable[[], None]) -> None:
        try:
            trabalho()
        except Exception:
            logger.exception("tarefa da LGPD: não deu para %s (%s); tenta no próximo ciclo", o_que, alvo)

    # ── exportação ──

    def gerar(self, exportacao_id: uuid.UUID, empresa_id: uuid.UUID) -> None:
        with self._sessao_do_tenant(empresa_id) as session:
            repo = ExportacoesSQL(session)
            exportacao = repo.travar_pendente(exportacao_id)
            if exportacao is None:
                return  # outra réplica pegou, ou já saiu de pendente
            try:
                self._gerar_arquivo(session, exportacao)
            except Exception:
                session.rollback()
                exportacao = repo.travar_pendente(exportacao_id)
                if exportacao is not None:
                    exportacao.falhar()
                    repo.salvar(exportacao)
                    session.commit()
                raise
            repo.salvar(exportacao)
            gravar_na_outbox(session, exportacao.eventos, _META)
            session.commit()
        self._auth.exportacao_pronta(
            exportacao.pedida_por.valor, exportacao.empresa_id, int(VALIDADE.total_seconds() // 3600)
        )

    def _gerar_arquivo(self, session: Session, exportacao: Exportacao) -> None:
        agora = self._agora()
        chave = Exportacao.chave_no_bucket(exportacao.empresa_id, exportacao.id)
        pessoas = self._nomes.de(exportacao.empresa_id, exportacao.pedida_por.valor)
        descritor, caminho = tempfile.mkstemp(prefix="nivelo-exportacao-", suffix=".zip")
        try:
            with os.fdopen(descritor, "w+b") as arquivo:
                quantos = montar_zip(session, exportacao.empresa_id, self._bucket, arquivo, pessoas, agora)
            tamanho = os.path.getsize(caminho)
            self._bucket.enviar_arquivo(chave, caminho, "application/zip")
        finally:
            os.unlink(caminho)
        exportacao.concluir(chave, tamanho, quantos, agora)

    def expirar(self, exportacao_id: uuid.UUID, empresa_id: uuid.UUID) -> None:
        with self._sessao_do_tenant(empresa_id) as session:
            modelo = session.scalar(
                select(ExportacaoModel)
                .where(ExportacaoModel.id == exportacao_id, ExportacaoModel.status == StatusDaExportacao.PRONTA.value)
                .with_for_update(skip_locked=True)
            )
            if modelo is None:
                return
            if modelo.object_key:
                self._bucket.apagar(modelo.object_key)
            modelo.object_key = None
            modelo.status = StatusDaExportacao.EXPIRADA.value
            session.commit()

    # ── exclusão ──

    def excluir(self, empresa_id: uuid.UUID) -> None:
        """Na ordem em que repetir não faz mal: Stripe, bucket, banco e auth-service. O commit vem
        por último; se o auth-service falhar, o banco volta atrás e a próxima rodada repete tudo."""
        eid = EmpresaId(empresa_id)
        with self._sessao_do_tenant(empresa_id) as session:
            repo = ExclusoesSQL(session, eid)
            exclusao = repo.obter(travar=True)
            agora = self._agora()
            if exclusao is None or not exclusao.vencida(agora):
                return
            CobrancaNoStripe(session, eid, self._gateway).excluir_cliente()
            self._bucket.apagar_prefixo(f"empresas/{eid}/")
            self._bucket.apagar_prefixo(f"exportacoes/{eid}/")
            exclusao.executar(agora)
            gravar_na_outbox(session, exclusao.eventos, _META)
            purgar(session, eid)
            self._auth.excluir_empresa(eid)
            session.commit()
        logger.info("empresa %s excluída (LGPD, ADR 019)", empresa_id)


async def rodar_tarefa(
    tarefa: TarefaDaPrivacidade, parar: asyncio.Event, intervalo_s: float = INTERVALO_PADRAO_S
) -> None:
    """Laço na API, como o relay: cada ciclo roda numa thread para não travar o event loop."""
    while not parar.is_set():
        try:
            await asyncio.to_thread(tarefa.ciclo)
        except Exception:
            logger.exception("tarefa da LGPD falhou neste ciclo")
        try:
            await asyncio.wait_for(parar.wait(), timeout=intervalo_s)
        except TimeoutError:
            pass
