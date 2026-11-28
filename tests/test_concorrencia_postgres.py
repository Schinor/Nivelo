"""Concorrência e isolamento no PostgreSQL de verdade (o SQLite não trava linha). Roda quando
POSTGRES_URL existe (CI e `docker run ... postgres:16` local); senão, é pulado.

Duas criações de obra ao mesmo tempo numa empresa Free: o `FOR UPDATE` na assinatura e o
READ COMMITTED (ADR 011, padrão do PostgreSQL) deixam passar só uma; a outra recebe 402. A
sessão usa a role nivelo_api, então a corrida acontece com a RLS ligada.
"""

import os
import threading
import uuid
from datetime import date

import pytest
from banco_de_teste import apagar_banco, criar_banco, migrar, motor_com_role
from test_migracoes import PASTAS

POSTGRES_URL = os.environ.get("POSTGRES_URL")
pytestmark = pytest.mark.skipif(not POSTGRES_URL, reason="defina POSTGRES_URL para os testes no PostgreSQL")
BANCO = "nivelo_concorrencia"


@pytest.fixture(scope="module")
def motores():
    from sqlalchemy import create_engine

    criar_banco(BANCO)
    migrar(BANCO, PASTAS["api"], "nivelo_api")
    api = motor_com_role(BANCO, "nivelo_api", pool_size=4)
    dono = create_engine(f"{POSTGRES_URL.rstrip('/')}/{BANCO}", connect_args={"options": "-c search_path=api"})
    yield api, dono
    api.dispose()
    dono.dispose()
    apagar_banco(BANCO)


def _corrida(motores, ja_tem_assinatura):
    motor, dono = motores
    from test_backend_proxy import setup_api_app

    setup_api_app()  # garante o pacote app da API
    from sqlalchemy import text
    from sqlalchemy.orm import sessionmaker

    from app.assinaturas.domain.planos import LimiteDoPlanoExcedido
    from app.assinaturas.infrastructure.direitos import ConsultaDireitosSQL
    from app.obras.application import handlers
    from app.obras.application.comandos import CriarObra, DadosDaObra
    from app.obras.infrastructure.unidade_de_trabalho import UnidadeDeTrabalhoDeObrasSQL
    from app.shared.application.contexto import TenantContext
    from app.shared.domain.ids import EmpresaId
    from app.shared.infrastructure.tenancy import definir_tenant

    empresa = EmpresaId(uuid.uuid4())
    if ja_tem_assinatura:
        with dono.begin() as c:  # preparação do teste, sem RLS
            c.execute(
                text("INSERT INTO assinaturas (empresa_id, plano, status) VALUES (:e, 'free', 'active')"),
                {"e": str(empresa.valor)},
            )
    ctx = TenantContext(empresa_id=empresa, usuario_id=1, papel="dono")
    Sessao = sessionmaker(bind=motor, autoflush=False)
    barreira = threading.Barrier(2)
    resultados = []

    def criar(nome):
        with Sessao() as s:
            definir_tenant(s, empresa.valor)
            uow = UnidadeDeTrabalhoDeObrasSQL(s, empresa, ConsultaDireitosSQL(s))
            dados = DadosDaObra(nome, "Rua 1", "Marília", "SP", "Jorge", date(2026, 11, 3), date(2027, 1, 1))
            barreira.wait()
            try:
                handlers.criar_obra(CriarObra(dados), ctx, uow)
                resultados.append("criou")
            except LimiteDoPlanoExcedido:
                resultados.append("402")
            except Exception as erro:  # o teste quer ver o erro, não um 500 escondido
                resultados.append(repr(erro)[:300])

    threads = [threading.Thread(target=criar, args=(f"Obra {i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    with dono.connect() as c:
        gravadas = c.execute(
            text("SELECT COUNT(*) FROM obras WHERE empresa_id = :e"), {"e": str(empresa.valor)}
        ).scalar()
    return sorted(resultados), gravadas


@pytest.mark.parametrize("ja_tem_assinatura", [True, False], ids=["assinatura-existente", "assinatura-a-criar"])
def test_duas_criacoes_simultaneas_no_free_so_uma_passa(motores, ja_tem_assinatura):
    for _ in range(5):
        resultados, gravadas = _corrida(motores, ja_tem_assinatura)
        assert resultados == ["402", "criou"] and gravadas == 1


def test_comando_roda_em_read_committed_com_o_tenant_no_banco(motores):
    """ADR 011: a transação do comando roda em READ COMMITTED (o padrão do PostgreSQL), e a
    sessão leva o tenant ao banco no início da transação (ADR 016)."""
    from test_backend_proxy import setup_api_app

    setup_api_app()
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.assinaturas.infrastructure.direitos import ConsultaDireitosSQL
    from app.obras.infrastructure.unidade_de_trabalho import UnidadeDeTrabalhoDeObrasSQL
    from app.shared.domain.ids import EmpresaId
    from app.shared.infrastructure.tenancy import definir_tenant

    motor, _ = motores
    empresa = EmpresaId(uuid.uuid4())
    with Session(motor) as s:
        definir_tenant(s, empresa.valor)
        with UnidadeDeTrabalhoDeObrasSQL(s, empresa, ConsultaDireitosSQL(s)):
            assert s.scalar(text("SHOW transaction_isolation")) == "read committed"
            assert s.scalar(text("SELECT current_setting('app.empresa_id')")) == str(empresa.valor)
