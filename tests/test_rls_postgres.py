"""Row-Level Security no PostgreSQL (ADR 016), com SQL cru: nada passa pelo ORM.

A RLS é a segunda barreira de tenancy, no próprio banco. Estes testes provam que ela segura
sozinha: sem a rede de segurança do ORM, uma consulta só enxerga as linhas do tenant da
transação, falha sem tenant e não grava linha de outra empresa.

Rodam quando POSTGRES_URL existe (superusuário de um PostgreSQL descartável); senão, são pulados.
"""

import os
import uuid

import pytest
from banco_de_teste import PASTA_DA_API, PASTA_DO_AUTH, apagar_banco, criar_banco, migrar, motor_com_role
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

POSTGRES_URL = os.environ.get("POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="defina POSTGRES_URL para os testes de RLS")
BANCO = "nivelo_testes_rls"

EMPRESA_A = "0190f3a0-0000-7000-8000-00000000000a"
EMPRESA_B = "0190f3a0-0000-7000-8000-00000000000b"
DEFINIR_TENANT = text("SELECT set_config('app.empresa_id', :e, true)")


@pytest.fixture(scope="module")
def banco():
    criar_banco(BANCO)
    migrar(BANCO, PASTA_DO_AUTH, "nivelo_auth")
    migrar(BANCO, PASTA_DA_API, "nivelo_api")
    dono = create_engine(f"{POSTGRES_URL.rstrip('/')}/{BANCO}")
    with dono.begin() as c:
        for empresa, nome in ((EMPRESA_A, "Obra de A"), (EMPRESA_B, "Obra de B")):
            c.execute(
                text(
                    "INSERT INTO api.obras (id, empresa_id, nome, logradouro, cidade, uf, cliente_nome,"
                    " data_inicio, previsao_termino, criado_por) VALUES (:id, :e, :n, 'Rua 1', 'Marília', 'SP',"
                    " 'Jorge', '2026-11-01', '2027-01-01', 1)"
                ),
                {"id": str(uuid.uuid4()), "e": empresa, "n": nome},
            )
        c.execute(text("INSERT INTO api.outbox (id, tipo, payload, ocorrido_em) VALUES (:id, 't', '{}', now())"),
                  {"id": str(uuid.uuid4())})  # fmt: skip
        c.execute(text("INSERT INTO auth.usuarios (nome, email, senha_hash) VALUES ('Ana', 'ana@x.com', 'h')"))
    dono.dispose()
    yield BANCO
    apagar_banco(BANCO)


@pytest.fixture
def api(banco):
    """Role nivelo_api, com uma conexão só no pool (para provar o reaproveitamento)."""
    motor = motor_com_role(banco, "nivelo_api", pool_size=1, max_overflow=0)
    yield motor
    motor.dispose()


def test_com_o_tenant_a_so_as_obras_de_a_aparecem(api):
    with api.begin() as c:
        c.execute(DEFINIR_TENANT, {"e": EMPRESA_A})
        linhas = c.execute(text("SELECT nome, empresa_id FROM api.obras")).all()
    assert [(n, str(e)) for n, e in linhas] == [("Obra de A", EMPRESA_A)]


def test_sem_tenant_definido_a_consulta_falha(api):
    with pytest.raises(DBAPIError, match="app.empresa_id"), api.begin() as c:
        c.execute(text("SELECT * FROM api.obras"))


def test_conexao_reaproveitada_do_pool_nao_herda_o_tenant_anterior(api):
    with api.begin() as c:
        c.execute(DEFINIR_TENANT, {"e": EMPRESA_A})
        assert c.execute(text("SELECT count(*) FROM api.obras")).scalar() == 1
        pid = c.execute(text("SELECT pg_backend_pid()")).scalar()
    with api.connect() as c:
        assert c.execute(text("SELECT pg_backend_pid()")).scalar() == pid  # a mesma conexão
        # O set_config foi local à transação: agora o valor é '' e o cast para uuid falha
        with pytest.raises(DBAPIError, match="uuid"):
            c.execute(text("SELECT * FROM api.obras"))


def test_with_check_recusa_gravar_linha_de_outra_empresa(api):
    with pytest.raises(ProgrammingError, match="row-level security"), api.begin() as c:
        c.execute(DEFINIR_TENANT, {"e": EMPRESA_A})
        c.execute(
            text(
                "INSERT INTO api.obras (id, empresa_id, nome, logradouro, cidade, uf, cliente_nome,"
                " data_inicio, previsao_termino, criado_por) VALUES (:id, :e, 'Intrusa', 'Rua 1', 'Marília', 'SP',"
                " 'Jorge', '2026-11-01', '2027-01-01', 1)"
            ),
            {"id": str(uuid.uuid4()), "e": EMPRESA_B},
        )


def test_with_check_recusa_mover_linha_para_outra_empresa(api):
    with api.begin() as c:
        c.execute(DEFINIR_TENANT, {"e": EMPRESA_A})
        with pytest.raises(ProgrammingError, match="row-level security"):
            c.execute(text("UPDATE api.obras SET empresa_id = :b"), {"b": EMPRESA_B})


@pytest.mark.parametrize("consulta", ["SELECT * FROM auth.usuarios", "SELECT * FROM api.outbox"])
def test_nivelo_api_nao_le_o_schema_auth_nem_a_outbox(api, consulta):
    with pytest.raises(ProgrammingError, match="permission denied"), api.begin() as c:
        c.execute(DEFINIR_TENANT, {"e": EMPRESA_A})
        c.execute(text(consulta))


def test_nivelo_api_grava_na_outbox_mas_nao_mexe_nos_eventos_do_stripe(api):
    with api.begin() as c:
        c.execute(text("INSERT INTO api.outbox (id, tipo, payload, ocorrido_em) VALUES (:id, 't', '{}', now())"),
                  {"id": str(uuid.uuid4())})  # fmt: skip
    with pytest.raises(ProgrammingError, match="permission denied"), api.begin() as c:
        c.execute(text("INSERT INTO api.stripe_eventos (event_id, tipo) VALUES ('evt_1', 't')"))


def test_nivelo_api_sistema_ignora_a_rls_e_le_a_outbox(banco):
    motor = motor_com_role(banco, "nivelo_api_sistema")
    try:
        with motor.begin() as c:
            assert c.execute(text("SELECT count(*) FROM api.obras")).scalar() == 2
            assert c.execute(text("SELECT count(*) FROM api.outbox")).scalar() >= 1
        with pytest.raises(ProgrammingError, match="permission denied"), motor.begin() as c:
            c.execute(text("SELECT * FROM auth.usuarios"))
    finally:
        motor.dispose()


def test_nivelo_auth_so_enxerga_o_schema_auth(banco):
    motor = motor_com_role(banco, "nivelo_auth", schema="auth")
    try:
        with motor.begin() as c:
            assert c.execute(text("SELECT count(*) FROM usuarios")).scalar() == 1
        with pytest.raises(ProgrammingError, match="permission denied"), motor.begin() as c:
            c.execute(text("SELECT * FROM api.obras"))
    finally:
        motor.dispose()


def test_email_e_unico_sem_distinguir_maiusculas_no_postgres(banco):
    motor = motor_com_role(banco, "nivelo_auth", schema="auth")
    try:
        with pytest.raises(DBAPIError, match="uq_usuarios_email_lower"), motor.begin() as c:
            c.execute(text("INSERT INTO usuarios (nome, email, senha_hash) VALUES ('Ana 2', 'ANA@x.com', 'h')"))
    finally:
        motor.dispose()


def test_todas_as_tabelas_com_empresa_id_tem_rls_forcada(banco):
    dono = create_engine(f"{POSTGRES_URL.rstrip('/')}/{banco}")
    try:
        with dono.connect() as c:
            com_empresa = set(
                c.execute(
                    text(
                        "SELECT table_name FROM information_schema.columns WHERE table_schema = 'api' AND column_name = 'empresa_id'"
                    )
                ).scalars()
            )
            protegidas = set(
                c.execute(
                    text(
                        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                        " WHERE n.nspname = 'api' AND c.relrowsecurity AND c.relforcerowsecurity"
                    )
                ).scalars()
            )
    finally:
        dono.dispose()
    assert com_empresa and com_empresa == protegidas
