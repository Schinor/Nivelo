"""Repositórios da privacidade na sessão do tenant: a rede de segurança do ORM e a RLS filtram
pela empresa, então um id de outra empresa simplesmente não aparece."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.privacidade.domain.exclusao import ExclusaoDaEmpresa, ExclusaoJaAgendada
from app.privacidade.domain.exportacao import Exportacao, ExportacaoEmAndamento, StatusDaExportacao
from app.privacidade.infrastructure.modelos import ExclusaoDaEmpresaModel, ExportacaoModel
from app.shared.domain.ids import EmpresaId, UsuarioId


def _utc(momento: datetime | None) -> datetime | None:
    if momento is None:
        return None
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def exportacao_de(m: ExportacaoModel) -> Exportacao:
    return Exportacao(
        id=m.id,
        empresa_id=EmpresaId(m.empresa_id),
        pedida_por=UsuarioId(m.pedida_por),
        pedida_em=_utc(m.pedida_em) or datetime.now(UTC),
        status=StatusDaExportacao(m.status),
        gerada_em=_utc(m.gerada_em),
        expira_em=_utc(m.expira_em),
        object_key=m.object_key,
        tamanho_bytes=m.tamanho_bytes,
    )


def exclusao_de(m: ExclusaoDaEmpresaModel) -> ExclusaoDaEmpresa:
    return ExclusaoDaEmpresa(
        empresa_id=EmpresaId(m.empresa_id),
        pedida_por=UsuarioId(m.pedida_por),
        pedida_em=_utc(m.pedida_em) or datetime.now(UTC),
        agendada_para=_utc(m.agendada_para) or datetime.now(UTC),
    )


class ExportacoesSQL:
    def __init__(self, session: Session) -> None:
        self._session = session

    def ha_pendente(self) -> bool:
        consulta = select(ExportacaoModel.id).where(ExportacaoModel.status == StatusDaExportacao.PENDENTE.value)
        return self._session.scalar(consulta.limit(1)) is not None

    def obter(self, exportacao_id: uuid.UUID) -> Exportacao | None:
        modelo = self._session.get(ExportacaoModel, exportacao_id)
        return exportacao_de(modelo) if modelo else None

    def travar_pendente(self, exportacao_id: uuid.UUID) -> Exportacao | None:
        """Para a tarefa: a linha fica travada até o commit; outra réplica pula a mesma linha."""
        consulta = (
            select(ExportacaoModel)
            .where(ExportacaoModel.id == exportacao_id, ExportacaoModel.status == StatusDaExportacao.PENDENTE.value)
            .with_for_update(skip_locked=True)
        )
        modelo = self._session.scalar(consulta)
        return exportacao_de(modelo) if modelo else None

    def recentes(self, limite: int) -> list[Exportacao]:
        consulta = select(ExportacaoModel).order_by(ExportacaoModel.pedida_em.desc()).limit(limite)
        return [exportacao_de(m) for m in self._session.scalars(consulta)]

    def salvar(self, exportacao: Exportacao) -> None:
        modelo = self._session.get(ExportacaoModel, exportacao.id)
        if modelo is None:
            modelo = ExportacaoModel(id=exportacao.id, empresa_id=exportacao.empresa_id.valor)
            self._session.add(modelo)
        modelo.status = exportacao.status.value
        modelo.pedida_por = exportacao.pedida_por.valor
        modelo.pedida_em = exportacao.pedida_em
        modelo.gerada_em = exportacao.gerada_em
        modelo.expira_em = exportacao.expira_em
        modelo.object_key = exportacao.object_key
        modelo.tamanho_bytes = exportacao.tamanho_bytes
        try:
            self._session.flush()
        except IntegrityError:
            # Dois pedidos ao mesmo tempo: o índice único parcial deixa passar só um
            raise ExportacaoEmAndamento from None


class ExclusoesSQL:
    def __init__(self, session: Session, empresa_id: EmpresaId) -> None:
        self._session = session
        self._empresa_id = empresa_id

    def obter(self, travar: bool = False) -> ExclusaoDaEmpresa | None:
        consulta = select(ExclusaoDaEmpresaModel).where(ExclusaoDaEmpresaModel.empresa_id == self._empresa_id.valor)
        if travar:
            consulta = consulta.with_for_update(skip_locked=True)
        modelo = self._session.scalar(consulta)
        return exclusao_de(modelo) if modelo else None

    def adicionar(self, exclusao: ExclusaoDaEmpresa) -> None:
        self._session.add(
            ExclusaoDaEmpresaModel(
                empresa_id=exclusao.empresa_id.valor,
                pedida_por=exclusao.pedida_por.valor,
                pedida_em=exclusao.pedida_em,
                agendada_para=exclusao.agendada_para,
            )
        )
        try:
            self._session.flush()
        except IntegrityError:
            raise ExclusaoJaAgendada from None

    def remover(self, exclusao: ExclusaoDaEmpresa) -> None:
        modelo = self._session.get(ExclusaoDaEmpresaModel, exclusao.empresa_id.valor)
        if modelo is not None:
            self._session.delete(modelo)
            self._session.flush()
