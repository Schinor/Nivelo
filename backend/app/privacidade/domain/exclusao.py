"""Exclusão da empresa (LGPD, art. 18, VI): pedida pelo dono, executada 30 dias depois.

Até a data a empresa funciona e o dono pode desistir. O nome da empresa digitado confirma
que a pessoa sabe o que está apagando.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.privacidade.domain.eventos import EmpresaExcluida, ExclusaoAgendada, ExclusaoCancelada
from app.shared.domain.erros import ErroDeDominio, RecursoNaoEncontrado
from app.shared.domain.eventos import EventoDeNegocio
from app.shared.domain.ids import EmpresaId, UsuarioId

PRAZO = timedelta(days=30)


class NomeDaEmpresaNaoConfere(ErroDeDominio):
    codigo = "confirmacao-nao-confere"
    status = 422
    titulo = "Confirmação não confere"

    def __init__(self) -> None:
        super().__init__("Digite o nome da empresa exatamente como ele aparece, para confirmar a exclusão.")


class ExclusaoJaAgendada(ErroDeDominio):
    codigo = "exclusao-ja-agendada"
    status = 409
    titulo = "Exclusão já agendada"

    def __init__(self) -> None:
        super().__init__("A exclusão desta empresa já está agendada.")


class SemExclusaoAgendada(RecursoNaoEncontrado):
    def __init__(self) -> None:
        super().__init__("Esta empresa não tem exclusão agendada.")


def _normalizado(texto: str) -> str:
    """Compara sem diferença de maiúsculas e de espaços nas pontas ou repetidos."""
    return " ".join(unicodedata.normalize("NFC", texto).casefold().split())


@dataclass
class ExclusaoDaEmpresa:
    empresa_id: EmpresaId
    pedida_por: UsuarioId
    pedida_em: datetime
    agendada_para: datetime
    eventos: list[EventoDeNegocio] = field(default_factory=list, repr=False, compare=False)

    @classmethod
    def agendar(
        cls,
        empresa_id: EmpresaId,
        quem: UsuarioId,
        nome_digitado: str,
        nome_da_empresa: str,
        agora: datetime,
        ja_agendada: bool,
    ) -> ExclusaoDaEmpresa:
        if ja_agendada:
            raise ExclusaoJaAgendada
        if not nome_digitado.strip() or _normalizado(nome_digitado) != _normalizado(nome_da_empresa):
            raise NomeDaEmpresaNaoConfere
        exclusao = cls(empresa_id=empresa_id, pedida_por=quem, pedida_em=agora, agendada_para=agora + PRAZO)
        exclusao.eventos.append(ExclusaoAgendada(empresa_id=empresa_id, ator_id=quem, agendada_para=exclusao.dia))
        return exclusao

    @property
    def dia(self) -> date:
        return self.agendada_para.date()

    def cancelar(self, quem: UsuarioId) -> None:
        self.eventos.append(ExclusaoCancelada(empresa_id=self.empresa_id, ator_id=quem))

    def vencida(self, agora: datetime) -> bool:
        return agora >= self.agendada_para

    def executar(self, agora: datetime) -> None:
        if not self.vencida(agora):
            raise ValueError(f"a exclusão de {self.empresa_id} é só em {self.agendada_para}")
        self.eventos.append(EmpresaExcluida(empresa_id=self.empresa_id, ator_id=self.pedida_por))
