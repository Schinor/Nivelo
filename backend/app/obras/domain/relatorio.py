"""Relatório RDO em PDF: o período pedido e o que o domínio exige dele."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.shared.domain.erros import ErroDeDominio

DIAS_NO_RELATORIO_MAXIMO = 31


class PeriodoDoRelatorioInvalido(ErroDeDominio):
    codigo = "periodo-do-relatorio-invalido"
    status = 422
    titulo = "Período do relatório inválido"


@dataclass(frozen=True, slots=True)
class PeriodoDoRelatorio:
    """De `de` até `ate`, com os dois dias incluídos, em no máximo 31 dias."""

    de: date
    ate: date

    def __post_init__(self) -> None:
        if self.ate < self.de:
            raise PeriodoDoRelatorioInvalido("A data final do relatório vem antes da inicial.")
        if self.dias > DIAS_NO_RELATORIO_MAXIMO:
            raise PeriodoDoRelatorioInvalido(
                f"O relatório cobre no máximo {DIAS_NO_RELATORIO_MAXIMO} dias e o período pedido tem {self.dias}."
                " Gere um relatório por mês."
            )

    @property
    def dias(self) -> int:
        return (self.ate - self.de).days + 1
