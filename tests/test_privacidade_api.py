"""Fase 19 (ADR 019): exportação dos dados e exclusão agendada da empresa, pela API e pela
tarefa de segundo plano, com JWT de verdade.

Dados (tests/conftest.py): empresa A com as obras A1 e A2; empresa B com B1. O bucket, o Stripe
e o auth-service são falsos; o banco é o dos testes (SQLite ou o PostgreSQL com RLS).
"""

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from conftest import DONO_A, EMPRESA_A, EMPRESA_B, OBRA_A1, OBRA_B1
from test_diarios_api import CLI, DONO, DONO_DE_B, ENC, anexar, novo, outbox, publicar
from test_diarios_api import ctx as ctx  # noqa: F401 - a fixture do diário (storage, relógio)
from test_obras_api import tk

pytestmark = pytest.mark.postgres

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
SEM_EMPRESA = tk(DONO_A, None, None)
NOME_DE_A = "Construtora Horizonte"


class Relogio:
    def __init__(self):
        self.momento = AGORA

    def agora(self):
        return self.momento

    def hoje(self):
        return self.momento.date()

    def __call__(self):
        return self.momento


class BucketFalso:
    """O bucket da privacidade em memória. As fotos vêm do StorageFalso dos diários."""

    def __init__(self, fotos):
        self.fotos = fotos
        self.objetos = {}
        self.apagados = []
        self.falhar_envio = False

    def pedacos(self, chave):
        if chave in self.fotos.objetos:
            return iter([b"JPEG:", chave.encode()])
        return None

    def enviar_arquivo(self, chave, caminho, content_type):
        if self.falhar_envio:
            raise OSError("garage fora do ar")
        with open(caminho, "rb") as arquivo:
            self.objetos[chave] = arquivo.read()

    def apagar(self, chave):
        self.objetos.pop(chave, None)
        self.apagados.append(chave)

    def apagar_prefixo(self, prefixo):
        assert prefixo.endswith("/")
        self.apagados.append(prefixo)
        for guardados in (self.objetos, self.fotos.objetos):
            for chave in [c for c in guardados if c.startswith(prefixo)]:
                del guardados[chave]

    def url_para_ler(self, chave, validade_s):
        return f"/storage/bucket/{chave}?X-Amz-Expires={validade_s}&X-Amz-Signature=get"


class AuthFalso:
    def __init__(self):
        self.prontas, self.agendadas, self.excluidas = [], [], []
        self.falhar_exclusao = False

    def exportacao_pronta(self, usuario_id, empresa_id, horas):
        self.prontas.append((usuario_id, str(empresa_id), horas))

    def exclusao_agendada(self, empresa_id, dia):
        self.agendadas.append((str(empresa_id), dia.isoformat()))

    def excluir_empresa(self, empresa_id):
        from app.shared.application.erros import DependenciaIndisponivel

        if self.falhar_exclusao:
            raise DependenciaIndisponivel("auth-service fora do ar")
        self.excluidas.append(str(empresa_id))


class NomesFalsos:
    def da_empresa_ativa(self, ctx):
        return {EMPRESA_A: NOME_DE_A, EMPRESA_B: "Alves Reformas"}[str(ctx.empresa_id)]

    def de(self, empresa_id, usuario_id):
        return {DONO_A: "Dona Marta"}


class StripeFalso:
    def __init__(self):
        self.chamadas = []

    def agendar_cancelamento(self, subscription_id, cancelar):
        self.chamadas.append(("agendar", subscription_id, cancelar))

    def excluir_cliente(self, customer_id):
        self.chamadas.append(("excluir", customer_id))


@pytest.fixture
def pv(ctx):  # noqa: F811 - a fixture importada de test_diarios_api
    from app.main import app
    from app.privacidade.api import dependencias
    from app.privacidade.infrastructure.tarefa import TarefaDaPrivacidade

    ctx.relogio, ctx.bucket, ctx.auth, ctx.stripe = Relogio(), BucketFalso(ctx.storage), AuthFalso(), StripeFalso()
    sobrepostas = {
        dependencias.relogio: lambda: ctx.relogio,
        dependencias.bucket_da_privacidade: lambda: ctx.bucket,
        dependencias.avisos_da_privacidade: lambda: ctx.auth,
        dependencias.nomes_da_empresa: NomesFalsos,
        dependencias.fabrica_do_gateway: lambda: lambda: ctx.stripe,
    }
    app.dependency_overrides.update(sobrepostas)
    ctx.tarefa = TarefaDaPrivacidade(
        ctx.SessionLocal, ctx.SessionLocal, ctx.bucket, ctx.auth, NomesFalsos(), lambda: ctx.stripe, ctx.relogio
    )
    yield ctx
    for dep in sobrepostas:
        app.dependency_overrides.pop(dep, None)


def _exportar(ctx, quem=DONO):
    return ctx.client.post("/api/empresa/exportacoes", headers=quem)


def _arquivo(ctx, exportacao_id, quem=DONO):
    return ctx.client.get(f"/api/empresa/exportacoes/{exportacao_id}/arquivo", headers=quem)


def _agendar(ctx, nome=NOME_DE_A, quem=DONO):
    return ctx.client.post("/api/empresa/exclusao", json={"nome_da_empresa": nome}, headers=quem)


def _linhas(ctx, modelo, empresa):
    from sqlalchemy import func, select

    from app.shared.infrastructure.tenancy import definir_tenant

    db = ctx.SessionLocal()
    try:
        definir_tenant(db, uuid.UUID(empresa))
        # O filtro de tenant do ORM não alcança o count() com select_from: o filtro vai explícito
        return db.scalar(select(func.count()).select_from(modelo).where(modelo.empresa_id == uuid.UUID(empresa)))
    finally:
        db.close()


def _assinatura_paga(ctx, empresa=EMPRESA_A):
    from app.assinaturas.infrastructure.modelos import AssinaturaModel
    from app.shared.infrastructure.tenancy import sem_tenant

    db = ctx.SessionLocal()
    with sem_tenant(db, "carga dos dados de teste"):
        db.merge(
            AssinaturaModel(
                empresa_id=uuid.UUID(empresa),
                plano="pro",
                status="active",
                stripe_customer_id=f"cus_{empresa[-4:]}",
                stripe_subscription_id=f"sub_{empresa[-4:]}",
            )
        )
        db.commit()
    db.close()


# ── Exportação ───────────────────────────────────────────────────────────────


def test_dono_pede_a_exportacao_e_a_segunda_pendente_e_409(pv):
    resp = _exportar(pv)

    assert resp.status_code == 202 and resp.json()["status"] == "pendente"
    [evento] = [e for e in outbox(pv) if e["tipo"] == "exportacao.pedida"]
    assert evento["recurso_id"] == resp.json()["id"] and evento["dados"] == {}
    segunda = _exportar(pv)
    assert segunda.status_code == 409
    assert segunda.json()["type"] == "https://nivelo/erros/exportacao-em-andamento"


def test_tarefa_gera_o_zip_so_com_os_dados_da_empresa_e_avisa_quem_pediu(pv):
    foto = anexar(pv, publicar(pv, novo(pv, atividades="Contrapiso da cozinha")))
    _exportar(pv)

    pv.tarefa.ciclo()

    [exportacao] = pv.client.get("/api/empresa/exportacoes", headers=DONO).json()
    assert exportacao["status"] == "pronta" and exportacao["expira_em"].startswith("2026-12-05T12:00")
    chave = f"exportacoes/{EMPRESA_A}/{exportacao['id']}.zip"
    assert exportacao["tamanho_bytes"] == len(pv.bucket.objetos[chave])
    with zipfile.ZipFile(io.BytesIO(pv.bucket.objetos[chave])) as zf:
        nomes = set(zf.namelist())
        obras = json.loads(zf.read("dados/obras.json"))
        diarios = json.loads(zf.read("dados/diarios.json"))
        foto_no_zip = "arquivos/" + foto["object_key"].removeprefix(f"empresas/{EMPRESA_A}/")
        assert zf.read(foto_no_zip) == b"JPEG:" + foto["object_key"].encode()
        assert json.loads(zf.read("pessoas.json")) == [{"id": DONO_A, "nome": "Dona Marta"}]
    assert {"LEIAME.txt", "dados/assinatura.json", "dados/comentarios.json"} <= nomes
    assert {o["id"] for o in obras} >= {OBRA_A1} and OBRA_B1 not in {o["id"] for o in obras}
    assert {o["empresa_id"] for o in obras} == {EMPRESA_A}
    assert [d["atividades"] for d in diarios] == ["Contrapiso da cozinha"]
    assert pv.auth.prontas == [(DONO_A, EMPRESA_A, 24)]
    [gerada] = [e for e in outbox(pv) if e["tipo"] == "exportacao.gerada"]
    assert gerada["ator_id"] == DONO_A and set(gerada["dados"]) == {"tamanho_bytes", "arquivos"}


def test_dono_baixa_por_url_de_10_minutos_e_o_dono_de_b_recebe_404(pv):
    exportacao_id = _exportar(pv).json()["id"]
    assert _arquivo(pv, exportacao_id).status_code == 404  # ainda pendente
    pv.tarefa.ciclo()

    resp = _arquivo(pv, exportacao_id)

    assert resp.status_code == 200 and resp.json()["expira_em_segundos"] == 600
    assert (
        f"exportacoes/{EMPRESA_A}/{exportacao_id}.zip" in resp.json()["url"]
        and "X-Amz-Expires=600" in resp.json()["url"]
    )
    assert _arquivo(pv, exportacao_id, quem=DONO_DE_B).status_code == 404
    assert _arquivo(pv, str(uuid.uuid4())).status_code == 404


def test_depois_de_24_horas_o_arquivo_sai_do_bucket_e_o_link_responde_404(pv):
    exportacao_id = _exportar(pv).json()["id"]
    pv.tarefa.ciclo()
    chave = f"exportacoes/{EMPRESA_A}/{exportacao_id}.zip"

    pv.relogio.momento = AGORA + timedelta(hours=23)
    pv.tarefa.ciclo()
    assert chave in pv.bucket.objetos

    pv.relogio.momento = AGORA + timedelta(hours=24, minutes=1)
    pv.tarefa.ciclo()

    assert chave not in pv.bucket.objetos
    assert pv.client.get("/api/empresa/exportacoes", headers=DONO).json()[0]["status"] == "expirada"
    assert _arquivo(pv, exportacao_id).status_code == 404


def test_falha_ao_gerar_marca_falhou_e_libera_um_novo_pedido(pv):
    pv.bucket.falhar_envio = True
    _exportar(pv)

    pv.tarefa.ciclo()  # o erro fica no log; o ciclo não levanta

    assert pv.client.get("/api/empresa/exportacoes", headers=DONO).json()[0]["status"] == "falhou"
    assert pv.auth.prontas == []
    assert _exportar(pv).status_code == 202


# ── Exclusão da empresa ──────────────────────────────────────────────────────


def test_nome_errado_responde_422_e_nada_e_agendado(pv):
    resp = _agendar(pv, nome="Construtora")

    assert resp.status_code == 422 and resp.json()["type"] == "https://nivelo/erros/confirmacao-nao-confere"
    assert pv.client.get("/api/empresa/exclusao", headers=DONO).status_code == 404


def test_dono_agenda_para_30_dias_avisa_os_donos_e_nao_agenda_duas_vezes(pv):
    resp = _agendar(pv, nome="  construtora HORIZONTE ")

    assert resp.status_code == 201, resp.text
    assert resp.json()["agendada_para"].startswith("2027-01-03T12:00")
    assert pv.client.get("/api/empresa/exclusao", headers=DONO).json() == resp.json()
    assert pv.auth.agendadas == [(EMPRESA_A, "2027-01-03")]
    [evento] = [e for e in outbox(pv) if e["tipo"] == "empresa.exclusao_agendada"]
    assert evento["recurso_id"] == EMPRESA_A and evento["dados"] == {"agendada_para": "2027-01-03"}
    assert _agendar(pv).status_code == 409


def test_assinatura_paga_para_de_renovar_e_volta_quando_o_dono_desiste(pv):
    from app.assinaturas.infrastructure.modelos import AssinaturaModel
    from app.shared.infrastructure.tenancy import definir_tenant

    _assinatura_paga(pv)

    assert _agendar(pv).status_code == 201
    assert pv.client.delete("/api/empresa/exclusao", headers=DONO).status_code == 204

    assert pv.stripe.chamadas == [("agendar", "sub_000a", True), ("agendar", "sub_000a", False)]
    db = pv.SessionLocal()
    definir_tenant(db, uuid.UUID(EMPRESA_A))
    assert db.get(AssinaturaModel, uuid.UUID(EMPRESA_A)).cancelar_no_fim is False
    db.close()
    assert [e["tipo"] for e in outbox(pv) if e["tipo"].startswith("empresa.")] == [
        "empresa.exclusao_agendada",
        "empresa.exclusao_cancelada",
    ]
    assert pv.client.get("/api/empresa/exclusao", headers=DONO).status_code == 404
    assert pv.client.delete("/api/empresa/exclusao", headers=DONO).status_code == 404


def test_antes_da_data_a_tarefa_nao_apaga_nada(pv):
    from app.obras.infrastructure.modelos import ObraModel

    _agendar(pv)
    pv.relogio.momento = AGORA + timedelta(days=29, hours=23)

    pv.tarefa.ciclo()

    assert _linhas(pv, ObraModel, EMPRESA_A) == 3 and pv.auth.excluidas == []  # 2 ativas e 1 removida


def test_na_data_a_empresa_some_do_banco_do_bucket_do_stripe_e_do_auth_e_b_fica(pv):
    from app.assinaturas.infrastructure.modelos import AssinaturaModel
    from app.obras.infrastructure.modelos import DiarioModel, ObraMembroModel, ObraModel
    from app.privacidade.infrastructure.modelos import ExclusaoDaEmpresaModel, ExportacaoModel

    foto = anexar(pv, publicar(pv, novo(pv)))
    _assinatura_paga(pv)
    _assinatura_paga(pv, EMPRESA_B)
    _exportar(pv)
    pv.tarefa.ciclo()
    _agendar(pv)

    pv.relogio.momento = AGORA + timedelta(days=30)
    pv.tarefa.ciclo()

    for modelo in (ObraModel, ObraMembroModel, DiarioModel, AssinaturaModel, ExportacaoModel, ExclusaoDaEmpresaModel):
        assert _linhas(pv, modelo, EMPRESA_A) == 0, modelo.__tablename__
    assert _linhas(pv, ObraModel, EMPRESA_B) == 1 and _linhas(pv, AssinaturaModel, EMPRESA_B) == 1
    assert foto["object_key"] not in pv.storage.objetos
    assert {f"empresas/{EMPRESA_A}/", f"exportacoes/{EMPRESA_A}/"} <= set(pv.bucket.apagados)
    assert not [c for c in pv.bucket.objetos if EMPRESA_A in c]
    assert ("excluir", "cus_000a") in pv.stripe.chamadas and ("excluir", "cus_000b") not in pv.stripe.chamadas
    assert pv.auth.excluidas == [EMPRESA_A]
    [evento] = [e for e in outbox(pv) if e["tipo"] == "empresa.excluida"]
    assert evento["ator_id"] == DONO_A and evento["empresa_id"] == EMPRESA_A and evento["dados"] == {}


def test_auth_service_fora_do_ar_desfaz_o_banco_e_a_proxima_rodada_termina(pv):
    from app.obras.infrastructure.modelos import ObraModel

    _agendar(pv)
    pv.relogio.momento = AGORA + timedelta(days=31)
    pv.auth.falhar_exclusao = True

    pv.tarefa.ciclo()

    assert _linhas(pv, ObraModel, EMPRESA_A) == 3
    assert pv.client.get("/api/empresa/exclusao", headers=DONO).status_code == 200

    pv.auth.falhar_exclusao = False
    pv.tarefa.ciclo()

    assert _linhas(pv, ObraModel, EMPRESA_A) == 0 and pv.auth.excluidas == [EMPRESA_A]


# ── Tenancy (404) e papel (403) ──────────────────────────────────────────────


ROTAS = [
    ("post", "/api/empresa/exportacoes", None),
    ("get", "/api/empresa/exportacoes", None),
    ("get", f"/api/empresa/exportacoes/{uuid.uuid4()}/arquivo", None),
    ("get", "/api/empresa/exclusao", None),
    ("post", "/api/empresa/exclusao", {"nome_da_empresa": NOME_DE_A}),
    ("delete", "/api/empresa/exclusao", None),
]


@pytest.mark.parametrize("quem", [ENC, CLI, SEM_EMPRESA], ids=["encarregado", "cliente", "sem-empresa"])
@pytest.mark.parametrize(("metodo", "url", "corpo"), ROTAS, ids=[f"{m} {u.split('/')[-1]}" for m, u, _ in ROTAS])
def test_so_o_dono_usa_as_rotas_da_lgpd(pv, quem, metodo, url, corpo):
    kwargs = {"headers": quem} | ({"json": corpo} if corpo else {})

    assert getattr(pv.client, metodo)(url, **kwargs).status_code == 403


def test_sem_token_responde_401(pv):
    assert pv.client.post("/api/empresa/exportacoes").status_code == 401


def test_dono_de_b_nao_ve_nem_desfaz_a_exclusao_de_a(pv):
    _agendar(pv)

    assert pv.client.get("/api/empresa/exclusao", headers=DONO_DE_B).status_code == 404
    assert pv.client.delete("/api/empresa/exclusao", headers=DONO_DE_B).status_code == 404
    assert pv.client.get("/api/empresa/exclusao", headers=DONO).status_code == 200


def test_dono_de_b_nao_lista_as_exportacoes_de_a(pv):
    _exportar(pv)

    assert pv.client.get("/api/empresa/exportacoes", headers=DONO_DE_B).json() == []
    assert _exportar(pv, quem=DONO_DE_B).status_code == 202  # a pendente de A não trava B
