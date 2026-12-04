"""Eventos da LGPD. Levam só ids e datas, nunca nome nem e-mail (ADR 019)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import ClassVar

from app.shared.domain.eventos import Dados, EventoDeNegocio


@dataclass(frozen=True, kw_only=True)
class EventoDaExportacao(EventoDeNegocio):
    recurso: ClassVar[str] = "exportacao"

    exportacao_id: uuid.UUID

    @property
    def recurso_id(self) -> str:
        return str(self.exportacao_id)


@dataclass(frozen=True, kw_only=True)
class ExportacaoPedida(EventoDaExportacao):
    tipo: str = "exportacao.pedida"


@dataclass(frozen=True, kw_only=True)
class ExportacaoGerada(EventoDaExportacao):
    tipo: str = "exportacao.gerada"
    tamanho_bytes: int
    arquivos: int

    def dados(self) -> Dados:
        return {"tamanho_bytes": self.tamanho_bytes, "arquivos": self.arquivos}


@dataclass(frozen=True, kw_only=True)
class EventoDaEmpresa(EventoDeNegocio):
    recurso: ClassVar[str] = "empresa"

    @property
    def recurso_id(self) -> str:
        return str(self.empresa_id)


@dataclass(frozen=True, kw_only=True)
class ExclusaoAgendada(EventoDaEmpresa):
    tipo: str = "empresa.exclusao_agendada"
    agendada_para: date

    def dados(self) -> Dados:
        return {"agendada_para": self.agendada_para.isoformat()}


@dataclass(frozen=True, kw_only=True)
class ExclusaoCancelada(EventoDaEmpresa):
    tipo: str = "empresa.exclusao_cancelada"


@dataclass(frozen=True, kw_only=True)
class EmpresaExcluida(EventoDaEmpresa):
    """O ator é quem pediu a exclusão, 30 dias antes."""

    tipo: str = "empresa.excluida"
