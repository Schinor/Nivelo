"""Consultas SQLAlchemy do relatório RDO. A sessão já vem presa ao tenant; a visibilidade da obra
é a mesma das telas (`obras_visiveis`), e só diários publicados entram, para todos os papéis."""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.obras.application.consultas import OcorrenciaDTO
from app.obras.application.relatorio import (
    DiarioDoRelatorio,
    FotoDoRelatorio,
    ObraDoRelatorio,
    RevisaoDoRelatorio,
)
from app.obras.domain.erros import ObraNaoEncontrada
from app.obras.domain.ids import ObraId
from app.obras.domain.relatorio import PeriodoDoRelatorio
from app.obras.infrastructure.consultas import obras_visiveis
from app.obras.infrastructure.modelos import (
    DiarioFotoModel,
    DiarioModel,
    DiarioRevisaoModel,
    ObraModel,
    OcorrenciaModel,
)
from app.shared.application.contexto import TenantContext


class ConsultaDoRelatorioSQL:
    def __init__(self, session: Session) -> None:
        self._session = session

    def obra(self, ctx: TenantContext, obra_id: ObraId) -> ObraDoRelatorio:
        o: ObraModel | None = self._session.scalars(
            obras_visiveis(ctx, select(ObraModel)).where(ObraModel.id == obra_id.valor)
        ).first()
        if o is None:
            raise ObraNaoEncontrada()
        return ObraDoRelatorio(
            id=str(o.id),
            nome=o.nome,
            logradouro=o.logradouro,
            cidade=o.cidade,
            uf=o.uf,
            cliente_nome=o.cliente_nome,
            data_inicio=o.data_inicio,
            previsao_termino=o.previsao_termino,
            status=o.status,
        )

    def diarios_publicados(
        self, ctx: TenantContext, obra_id: ObraId, periodo: PeriodoDoRelatorio
    ) -> list[DiarioDoRelatorio]:
        self.obra(ctx, obra_id)  # a mesma visibilidade, mesmo se alguém chamar só esta consulta
        diarios = list(
            self._session.scalars(
                select(DiarioModel)
                .where(
                    DiarioModel.empresa_id == ctx.empresa_id.valor,
                    DiarioModel.obra_id == obra_id.valor,
                    DiarioModel.status == "publicado",
                    DiarioModel.data >= periodo.de,
                    DiarioModel.data <= periodo.ate,
                )
                .order_by(DiarioModel.data, DiarioModel.id)
            )
        )
        if not diarios:
            return []
        ids = [d.id for d in diarios]
        filtro = {"empresa_id": ctx.empresa_id.valor}

        ocorrencias: dict[uuid.UUID, list[OcorrenciaDTO]] = defaultdict(list)
        for o in self._session.scalars(
            select(OcorrenciaModel)
            .filter_by(**filtro)
            .where(OcorrenciaModel.diario_id.in_(ids))
            .order_by(OcorrenciaModel.criado_em, OcorrenciaModel.id)
        ):
            ocorrencias[o.diario_id].append(OcorrenciaDTO(o.id, o.tipo, o.descricao, o.impacto_prazo_dias))

        fotos: dict[uuid.UUID, list[FotoDoRelatorio]] = defaultdict(list)
        for f in self._session.scalars(
            select(DiarioFotoModel)
            .filter_by(**filtro)
            .where(DiarioFotoModel.diario_id.in_(ids))
            .order_by(DiarioFotoModel.criado_em, DiarioFotoModel.id)
        ):
            fotos[f.diario_id].append(FotoDoRelatorio(f.object_key, f.legenda, f.apos_publicacao))

        revisoes: dict[uuid.UUID, list[RevisaoDoRelatorio]] = defaultdict(list)
        for r in self._session.scalars(
            select(DiarioRevisaoModel)
            .filter_by(**filtro)
            .where(DiarioRevisaoModel.diario_id.in_(ids))
            .order_by(DiarioRevisaoModel.criado_em, DiarioRevisaoModel.versao_anterior)
        ):
            revisoes[r.diario_id].append(RevisaoDoRelatorio(r.criado_em, r.motivo))

        return [
            DiarioDoRelatorio(
                data=d.data,
                clima_manha=d.clima_manha,
                clima_tarde=d.clima_tarde,
                condicao=d.condicao,
                atividades=d.atividades,
                efetivo=d.efetivo,
                observacoes=d.observacoes,
                autor_id=d.autor_id,
                publicado_em=d.publicado_em,
                ocorrencias=ocorrencias[d.id],
                fotos=fotos[d.id],
                revisoes=revisoes[d.id],
            )
            for d in diarios
        ]
