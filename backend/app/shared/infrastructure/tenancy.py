"""Rede de segurança de tenancy no ORM (docs/adr/004).

Toda consulta ORM (SELECT, UPDATE, DELETE) que envolve um modelo `TemEmpresa` recebe o filtro
`empresa_id = <empresa da sessão>`. Uma consulta assim numa sessão **sem tenant definido falha**
em vez de devolver dados de todas as empresas. Inserções e alterações também são conferidas.

A empresa da sessão fica em `session.info["empresa_id"]`, preenchida pela dependência da API a
partir da `TenantContext` (que vem só do JWT). Exceções explícitas (painel admin, webhook do
Stripe, relay da outbox) usam `sem_tenant(session, motivo)`, revisadas em PR.

Os repositórios continuam recebendo o `empresa_id` no construtor: esta é a segunda camada.

No PostgreSQL a RLS é a barreira seguinte, no próprio banco (ADR 016): no início de cada
transação a sessão executa `set_config('app.empresa_id', <empresa>, true)`, local à transação,
e as políticas `tenant_isolamento` comparam cada linha com esse valor. Sem tenant, a consulta
falha no banco. Dentro de um `sem_tenant(...)`, a `SessaoDaApi` manda as consultas para o
engine da role `nivelo_api_sistema` (BYPASSRLS).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, SessionTransaction, mapped_column, with_loader_criteria

from app.shared.infrastructure.tipos import UUIDNativo

CHAVE_EMPRESA = "empresa_id"
CHAVE_SEM_TENANT = "sem_tenant"
CHAVE_MOTOR_DO_SISTEMA = "motor_do_sistema"
_DEFINIR_NO_BANCO = text("SELECT set_config('app.empresa_id', :empresa, true)")


class TemEmpresa:
    """Mixin dos modelos ORM que pertencem a uma empresa: traz a coluna `empresa_id`."""

    empresa_id: Mapped[uuid.UUID] = mapped_column(UUIDNativo(), nullable=False)


class TenantNaoDefinido(RuntimeError):
    """Consulta ou gravação de dado de empresa numa sessão sem tenant."""


class TenantDivergente(RuntimeError):
    """Tentativa de gravar dado de uma empresa numa sessão de outra."""


class SessaoDaApi(Session):
    """Sessão da API: dentro de um `sem_tenant(...)`, usa o engine da role sem RLS.

    O engine vem de `info[CHAVE_MOTOR_DO_SISTEMA]` (ver app/core/database.py). Sem ele (SQLite dos
    testes), a sessão usa o engine de sempre.
    """

    def get_bind(self, mapper: Any = None, clause: Any = None, **kw: Any) -> Engine | Connection:
        if self.info.get(CHAVE_SEM_TENANT):
            motor = self.info.get(CHAVE_MOTOR_DO_SISTEMA)
            if motor is not None:
                return motor  # type: ignore[no-any-return]
        return super().get_bind(mapper=mapper, clause=clause, **kw)


def _no_postgres(conexao: Connection) -> bool:
    return conexao.dialect.name == "postgresql"


def _levar_tenant_ao_banco(session: Session, _transacao: SessionTransaction, conexao: Connection) -> None:
    """`after_begin`: cada conexão que entra na transação recebe o tenant da sessão."""
    empresa = session.info.get(CHAVE_EMPRESA)
    if empresa is None or session.info.get(CHAVE_SEM_TENANT) or not _no_postgres(conexao):
        return
    conexao.execute(_DEFINIR_NO_BANCO, {"empresa": str(empresa)})


def definir_tenant(session: Session, empresa_id: uuid.UUID) -> None:
    session.info[CHAVE_EMPRESA] = empresa_id
    session.info.pop(CHAVE_SEM_TENANT, None)
    if session.in_transaction():
        # A transação já começou (com outro tenant ou sem nenhum): atualiza o valor no banco
        conexao = session.connection()
        if _no_postgres(conexao):
            conexao.execute(_DEFINIR_NO_BANCO, {"empresa": str(empresa_id)})


@contextmanager
def sem_tenant(session: Session, motivo: str) -> Iterator[Session]:
    """Libera a sessão do filtro de empresa. `motivo` documenta a exceção (aparece em revisão)."""
    if not motivo.strip():
        raise ValueError("informe o motivo para usar uma sessão sem tenant")
    anterior = session.info.get(CHAVE_SEM_TENANT)
    session.info[CHAVE_SEM_TENANT] = motivo
    try:
        yield session
    finally:
        if anterior is None:
            session.info.pop(CHAVE_SEM_TENANT, None)
        else:
            session.info[CHAVE_SEM_TENANT] = anterior


def _empresa_da_sessao(session: Session) -> uuid.UUID | None:
    if session.info.get(CHAVE_SEM_TENANT):
        return None
    empresa = session.info.get(CHAVE_EMPRESA)
    if empresa is None:
        raise TenantNaoDefinido("consulta a dado de empresa numa sessão sem tenant definido")
    return empresa  # type: ignore[no-any-return]


def _filtrar_por_empresa(estado: ORMExecuteState) -> None:
    if not (estado.is_select or estado.is_update or estado.is_delete):
        return
    if not any(issubclass(m.class_, TemEmpresa) for m in estado.all_mappers):
        return
    empresa = _empresa_da_sessao(estado.session)
    if empresa is None:
        return
    estado.statement = estado.statement.options(
        with_loader_criteria(TemEmpresa, lambda cls: cls.empresa_id == empresa, include_aliases=True)
    )


def _conferir_gravacoes(session: Session, _contexto: Any, _instancias: Any) -> None:
    objetos = [o for o in list(session.new) + list(session.dirty) if isinstance(o, TemEmpresa)]
    if not objetos:
        return
    empresa = _empresa_da_sessao(session)
    if empresa is None:
        return
    for obj in objetos:
        if obj.empresa_id is None:
            obj.empresa_id = empresa
        elif obj.empresa_id != empresa:
            raise TenantDivergente(f"{type(obj).__name__} de outra empresa numa sessão de {empresa}")


def ligar_rede_de_seguranca(alvo: type[Session] = Session) -> None:
    """Registra os eventos uma vez por classe de sessão (idempotente)."""
    if not event.contains(alvo, "do_orm_execute", _filtrar_por_empresa):
        event.listen(alvo, "do_orm_execute", _filtrar_por_empresa)
    if not event.contains(alvo, "before_flush", _conferir_gravacoes):
        event.listen(alvo, "before_flush", _conferir_gravacoes)
    if not event.contains(alvo, "after_begin", _levar_tenant_ao_banco):
        event.listen(alvo, "after_begin", _levar_tenant_ao_banco)


ligar_rede_de_seguranca()
