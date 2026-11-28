"""Banco dos testes da API: SQLite em memória por padrão, ou o PostgreSQL de verdade.

Com `NIVELO_TESTES_NO_POSTGRES=1` e `POSTGRES_URL` definidos (superusuário, sem o nome do
banco), os testes marcados com `postgres` (tenancy, política de plano e constraints) rodam num
banco criado do jeito da produção (ADR 016):

- `db/postgres/10_roles_e_schemas.sql` cria as roles e os schemas;
- o Alembic roda como `nivelo_migracao`;
- a API dos testes conecta como `nivelo_api` (sujeita à RLS) e, nas sessões `sem_tenant`, como
  `nivelo_api_sistema`. As conexões entram como superusuário e trocam de role pela opção
  `-c role=...`, então nenhuma senha de role é alterada.

O banco nasce uma vez por execução e é esvaziado (TRUNCATE) antes de cada teste. Use um
PostgreSQL descartável: o script cria as roles no servidor inteiro.

No CI: `NIVELO_TESTES_NO_POSTGRES=1 pytest -m postgres` (ver .github/workflows/ci-cd.yml).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

RAIZ = Path(__file__).resolve().parents[1]
PASTA_DA_API = RAIZ / "backend"
PASTA_DO_AUTH = RAIZ / "auth-service"
INICIALIZACAO = RAIZ / "db" / "postgres" / "10_roles_e_schemas.sql"
BANCO = "nivelo_testes_api"

_motores: dict[str, Engine] | None = None


def no_postgres() -> bool:
    return os.environ.get("NIVELO_TESTES_NO_POSTGRES") == "1" and bool(os.environ.get("POSTGRES_URL"))


def url_do_servidor() -> str:
    return os.environ["POSTGRES_URL"].rstrip("/")


def url_com_role(banco: str, role: str) -> str:
    """URL de superusuário que entra no banco já com a role da aplicação (`-c role=...`)."""
    return f"{url_do_servidor()}/{banco}?options=-c%20role%3D{role}"


def motor_com_role(banco: str, role: str, schema: str = "api", **opcoes: Any) -> Engine:
    return create_engine(
        f"{url_do_servidor()}/{banco}",
        connect_args={"options": f"-c role={role} -c search_path={schema}"},
        pool_pre_ping=True,
        **opcoes,
    )


def criar_banco(banco: str) -> None:
    """Banco vazio com as roles e os schemas do Nivelo (db/postgres/10_roles_e_schemas.sql)."""
    servidor = create_engine(f"{url_do_servidor()}/postgres", isolation_level="AUTOCOMMIT")
    with servidor.connect() as c:
        c.exec_driver_sql(f"DROP DATABASE IF EXISTS {banco} WITH (FORCE)")
        c.exec_driver_sql(f"CREATE DATABASE {banco}")
    servidor.dispose()
    no_banco = create_engine(f"{url_do_servidor()}/{banco}")
    with no_banco.begin() as c:
        # Direto no cursor do driver e sem parâmetros: o psycopg aceita vários comandos assim, e
        # não trata o %I do format() como placeholder
        c.connection.cursor().execute(INICIALIZACAO.read_text(encoding="utf-8"))
    no_banco.dispose()


def apagar_banco(banco: str) -> None:
    servidor = create_engine(f"{url_do_servidor()}/postgres", isolation_level="AUTOCOMMIT")
    with servidor.connect() as c:
        c.exec_driver_sql(f"DROP DATABASE IF EXISTS {banco} WITH (FORCE)")
    servidor.dispose()


def migrar(banco: str, pasta: Path, role_da_aplicacao: str) -> None:
    """`alembic upgrade head` como nivelo_migracao, do jeito do boot da imagem."""
    env = {
        **os.environ,
        "MIGRACAO_DATABASE_URL": url_com_role(banco, "nivelo_migracao"),
        "DATABASE_URL": url_com_role(banco, role_da_aplicacao),
        "SECRET_KEY": "teste",
    }
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=pasta, env=env, capture_output=True, text=True
    )
    if r.returncode != 0:
        raise RuntimeError(f"alembic upgrade head falhou no PostgreSQL:\n{r.stderr[-2000:]}")


def _criar_postgres() -> dict[str, Engine]:
    criar_banco(BANCO)
    migrar(BANCO, PASTA_DA_API, "nivelo_api")
    return {
        # Superusuário (passa por cima da RLS), no schema api: preparar e conferir dados direto
        "dono": create_engine(
            f"{url_do_servidor()}/{BANCO}", connect_args={"options": "-c search_path=api"}, pool_pre_ping=True
        ),
        "api": motor_com_role(BANCO, "nivelo_api"),
        "sistema": motor_com_role(BANCO, "nivelo_api_sistema"),
    }


def _esvaziar(dono: Engine) -> None:
    """Apaga as linhas de todas as tabelas do schema api, menos a versão do Alembic."""
    with dono.begin() as c:
        tabelas = c.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'api' AND tablename NOT LIKE 'alembic_version%'")
        ).scalars()
        nomes = ", ".join(f"api.{t}" for t in tabelas)
        if nomes:
            c.exec_driver_sql(f"TRUNCATE {nomes} CASCADE")


def motores_do_postgres() -> dict[str, Engine]:
    """Os motores do banco de testes (`dono`, `api`, `sistema`), já esvaziado."""
    global _motores
    if _motores is None:
        _motores = _criar_postgres()
    _esvaziar(_motores["dono"])
    return _motores


def motor_da_api(metadata) -> Engine:
    """Motor limpo para um teste (role nivelo_api no PostgreSQL). `metadata` é o `Base.metadata`
    da API já importada."""
    if no_postgres():
        return motores_do_postgres()["api"]
    motor = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata.create_all(bind=motor)
    return motor


def sessoes_da_api(metadata) -> sessionmaker:
    """Fábrica de sessões como a da produção: `SessaoDaApi`, que usa a role sem RLS dentro de um
    `sem_tenant`. Chame depois de o pacote `app` da API estar importado."""
    from app.shared.infrastructure.tenancy import CHAVE_MOTOR_DO_SISTEMA, SessaoDaApi

    motor = motor_da_api(metadata)
    sistema = motores_do_postgres()["sistema"] if no_postgres() else None
    return sessionmaker(
        class_=SessaoDaApi, autocommit=False, autoflush=False, bind=motor, info={CHAVE_MOTOR_DO_SISTEMA: sistema}
    )


def fabrica_sem_tenant(sessoes: sessionmaker, motivo: str = "conferência do teste") -> Any:
    """Sessões que nascem dentro de um `sem_tenant`: no PostgreSQL vão para a role do sistema,
    como o relay da outbox na produção (a nivelo_api só grava na outbox, não lê)."""
    from functools import partial

    from app.shared.infrastructure.tenancy import CHAVE_SEM_TENANT

    return partial(sessoes, info={CHAVE_SEM_TENANT: motivo})
