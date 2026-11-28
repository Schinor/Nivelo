"""Abre a transação de um comando fora da unidade de trabalho (ADR 011)."""

from __future__ import annotations

from sqlalchemy.orm import Session


def abrir_transacao_de_comando(session: Session) -> None:
    """Descarta o retrato das leituras anteriores: o comando começa numa transação nova.

    No PostgreSQL o isolamento padrão já é READ COMMITTED (ADR 011 e 016), então cada comando
    enxerga o que as outras transações já gravaram, e o `FOR UPDATE` espera a trava em vez de
    falhar por uma linha alterada depois do retrato.
    """
    session.rollback()
