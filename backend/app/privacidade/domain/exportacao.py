"""Exportação dos dados da empresa (LGPD, art. 18, V).

Pedida pelo dono, gerada em segundo plano, disponível por 24 h e depois apagada. Uma pendente
por empresa: pedir outra antes de a primeira ficar pronta é um conflito.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from app.privacidade.domain.eventos import ExportacaoGerada, ExportacaoPedida
from app.shared.domain.erros import ErroDeDominio, RecursoNaoEncontrado
from app.shared.domain.eventos import EventoDeNegocio
from app.shared.domain.ids import EmpresaId, UsuarioId, uuid7

VALIDADE = timedelta(hours=24)


class StatusDaExportacao(StrEnum):
    PENDENTE = "pendente"
    PRONTA = "pronta"
    EXPIRADA = "expirada"
    FALHOU = "falhou"


class ExportacaoEmAndamento(ErroDeDominio):
    codigo = "exportacao-em-andamento"
    status = 409
    titulo = "Exportação em andamento"

    def __init__(self) -> None:
        super().__init__("Já existe uma exportação sendo preparada. Você recebe um e-mail quando ela ficar pronta.")


class ExportacaoIndisponivel(RecursoNaoEncontrado):
    """Não existe, é de outra empresa, ainda não ficou pronta ou já expirou: tudo responde 404."""

    def __init__(self) -> None:
        super().__init__("Exportação não encontrada ou não está mais disponível.")


@dataclass
class Exportacao:
    id: uuid.UUID
    empresa_id: EmpresaId
    pedida_por: UsuarioId
    pedida_em: datetime
    status: StatusDaExportacao = StatusDaExportacao.PENDENTE
    gerada_em: datetime | None = None
    expira_em: datetime | None = None
    object_key: str | None = None
    tamanho_bytes: int | None = None
    eventos: list[EventoDeNegocio] = field(default_factory=list, repr=False, compare=False)

    @classmethod
    def pedir(cls, empresa_id: EmpresaId, quem: UsuarioId, agora: datetime, ja_pendente: bool) -> Exportacao:
        if ja_pendente:
            raise ExportacaoEmAndamento
        exportacao = cls(id=uuid7(), empresa_id=empresa_id, pedida_por=quem, pedida_em=agora)
        exportacao.eventos.append(ExportacaoPedida(empresa_id=empresa_id, ator_id=quem, exportacao_id=exportacao.id))
        return exportacao

    @staticmethod
    def chave_no_bucket(empresa_id: EmpresaId, exportacao_id: uuid.UUID) -> str:
        return f"exportacoes/{empresa_id}/{exportacao_id}.zip"

    def concluir(self, object_key: str, tamanho_bytes: int, arquivos: int, agora: datetime) -> None:
        if self.status is not StatusDaExportacao.PENDENTE:
            raise ValueError(f"exportação {self.id} não está pendente ({self.status})")
        self.status = StatusDaExportacao.PRONTA
        self.object_key = object_key
        self.tamanho_bytes = tamanho_bytes
        self.gerada_em = agora
        self.expira_em = agora + VALIDADE
        self.eventos.append(
            ExportacaoGerada(
                empresa_id=self.empresa_id,
                ator_id=self.pedida_por,
                exportacao_id=self.id,
                tamanho_bytes=tamanho_bytes,
                arquivos=arquivos,
            )
        )

    def falhar(self) -> None:
        self.status = StatusDaExportacao.FALHOU

    def disponivel(self, agora: datetime) -> bool:
        return self.status is StatusDaExportacao.PRONTA and self.expira_em is not None and agora < self.expira_em

    def exigir_disponivel(self, agora: datetime) -> str:
        if not self.disponivel(agora) or self.object_key is None:
            raise ExportacaoIndisponivel
        return self.object_key

    def expirar(self) -> str | None:
        """Marca como expirada e devolve a chave do arquivo a apagar do bucket."""
        chave, self.object_key = self.object_key, None
        self.status = StatusDaExportacao.EXPIRADA
        return chave
