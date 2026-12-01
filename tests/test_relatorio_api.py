"""Fase 18: relatório RDO em PDF e o logo da empresa, pela API, com JWT de verdade.

Dados (tests/conftest.py): empresa A com as obras A1 (encarregados ENC_A e MULTI) e A2 (cliente
CLI_A); empresa B com B1. O PDF é gerado pelo WeasyPrint de verdade; o storage é simulado em
memória e devolve imagens geradas pelo Pillow; os nomes vêm de um auth-service falso.
"""

import uuid
from io import BytesIO

import pytest
from conftest import CLI_A, DONO_A, EMPRESA_A, ENC_A, OBRA_A1, OBRA_A2, OBRA_B1
from test_diarios_api import CLI, DONO, DONO_DE_B, ENC, anexar, editar, novo, outbox, publicar
from test_diarios_api import ctx as ctx  # noqa: F401 - a fixture do diário (storage, relógio)
from test_logo_api import LogoNoStorage, _imagem, _plano, logo
from test_obras_api import tk

# Tenancy, papéis e plano: rodam também no PostgreSQL (tests/banco_de_teste.py)
pytestmark = pytest.mark.postgres

DEZEMBRO = {"de": "2026-11-01", "ate": "2026-11-30"}
SEM_EMPRESA = tk(DONO_A, None, None)


class NomesFalsos:
    def __init__(self):
        self.pedidos = []

    def da_empresa_ativa(self, ctx):
        from app.obras.application.relatorio import NomesDaEmpresa

        self.pedidos.append(str(ctx.empresa_id))
        return NomesDaEmpresa(
            empresa="Construtora Horizonte",
            pessoas={DONO_A: "Dona Marta", ENC_A: "Encarregado Zeca", CLI_A: "Cliente Jorge"},
        )


@pytest.fixture
def rel(ctx):  # noqa: F811 - a fixture importada de test_diarios_api
    from app.main import app
    from app.obras.api import dependencias
    from app.obras.infrastructure.relatorio_pdf import RenderizadorWeasyPrint

    ctx.nomes = NomesFalsos()
    ctx.bucket = LogoNoStorage(ctx.storage)
    app.dependency_overrides[dependencias.nomes_da_empresa] = lambda: ctx.nomes
    app.dependency_overrides[dependencias.renderizador_de_relatorio] = lambda: RenderizadorWeasyPrint(ctx.bucket)
    app.dependency_overrides[dependencias.armazenamento_do_logo] = lambda: ctx.bucket
    yield ctx
    for dep in (
        dependencias.nomes_da_empresa,
        dependencias.renderizador_de_relatorio,
        dependencias.armazenamento_do_logo,
    ):
        app.dependency_overrides.pop(dep, None)


def relatorio(ctx, obra=OBRA_A1, quem=DONO, **periodo):
    return ctx.client.get(f"/api/obras/{obra}/relatorio", params={**DEZEMBRO, **periodo}, headers=quem)


def texto(resp):
    from pypdf import PdfReader

    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/pdf"
    return "\n".join(p.extract_text() for p in PdfReader(BytesIO(resp.content)).pages)


def imagens(resp):
    from pypdf import PdfReader

    return sum(len(p.images) for p in PdfReader(BytesIO(resp.content)).pages)


# ── Conteúdo ─────────────────────────────────────────────────────────────────


def test_dono_baixa_o_pdf_com_os_diarios_publicados_e_o_evento(rel):
    pub = publicar(rel, novo(rel, data="2026-11-03", atividades="Contrapiso da cozinha"))
    anexar(rel, pub, legenda="Contrapiso pronto")

    resp = relatorio(rel)

    t = texto(resp)
    assert "Construtora Horizonte" in t and "Casa do Jorge" in t and "Relatório Diário de Obra" in t
    assert "Contrapiso da cozinha" in t and "Registrado por Encarregado Zeca" in t and "Chuva às 15h" in t
    assert "Contrapiso pronto" in t and "anexada depois da publicação" in t
    assert imagens(resp) == 1
    assert 'filename="rdo-casa-do-jorge-2026-11-01-a-2026-11-30.pdf"' in resp.headers["content-disposition"]
    assert resp.headers["cache-control"] == "no-store"
    [evento] = [e for e in outbox(rel) if e["tipo"] == "relatorio.emitido"]
    assert evento["ator_papel"] == "dono" and evento["recurso_id"] == OBRA_A1
    assert evento["dados"] == {"de": "2026-11-01", "ate": "2026-11-30", "diarios": 1, "fotos": 1, "com_logo": 0}
    assert rel.nomes.pedidos == [EMPRESA_A]


def test_rascunho_nao_entra_no_pdf_de_ninguem(rel):
    publicar(rel, novo(rel, data="2026-11-02", atividades="Fundação concretada"))
    novo(rel, data="2026-11-03", atividades="TEXTO DO RASCUNHO")

    for quem in (DONO, ENC):
        t = texto(relatorio(rel, quem=quem))
        assert "Fundação concretada" in t and "TEXTO DO RASCUNHO" not in t


def test_pdf_do_cliente_nao_tem_texto_de_rascunho(rel):
    publicar(rel, novo(rel, obra=OBRA_A2, quem=DONO, data="2026-11-02", atividades="Muro levantado"), quem=DONO)
    novo(rel, obra=OBRA_A2, quem=DONO, data="2026-11-03", atividades="RASCUNHO SIGILOSO")

    t = texto(relatorio(rel, obra=OBRA_A2, quem=CLI))

    assert "Muro levantado" in t and "RASCUNHO SIGILOSO" not in t
    assert "1 diário publicado em 30 dias" in t


def test_diario_revisado_mostra_a_data_e_o_motivo(rel):
    pub = publicar(rel, novo(rel, data="2026-11-03"))
    resp = editar(rel, pub, efetivo=6, motivo="Efetivo contado errado")
    assert resp.status_code == 200, resp.text

    t = texto(relatorio(rel))

    assert "revisado em 04/11/2026" in t and "motivo: Efetivo contado errado" in t and "6 pessoas" in t


def test_so_os_diarios_do_periodo_entram(rel):
    publicar(rel, novo(rel, data="2026-10-31", atividades="FORA DO PERIODO"))
    publicar(rel, novo(rel, data="2026-11-01", atividades="Primeiro dia"))

    t = texto(relatorio(rel, de="2026-11-01", ate="2026-11-01"))

    assert "Primeiro dia" in t and "FORA DO PERIODO" not in t


def test_periodo_sem_diarios_gera_pdf_avisando(rel):
    assert "Nenhum diário publicado neste período" in texto(relatorio(rel))


def test_foto_que_sumiu_do_bucket_nao_derruba_o_relatorio(rel):
    pub = publicar(rel, novo(rel, data="2026-11-03"))
    foto = anexar(rel, pub)
    del rel.storage.objetos[foto["object_key"]]

    t = texto(relatorio(rel))

    assert "Foto indisponível" in t


def test_texto_do_diario_e_escapado_e_nao_busca_nada_fora(rel):
    publicar(rel, novo(rel, data="2026-11-03", atividades='<img src="http://exemplo.com/x.png"> <b>negrito</b>'))

    resp = relatorio(rel)

    t = texto(resp)
    assert '<img src="http://exemplo.com/x.png">' in t and "<b>negrito</b>" in t
    assert imagens(resp) == 0


def test_renderizador_so_carrega_imagens_embutidas(rel, monkeypatch, tmp_path):
    from pypdf import PdfReader

    from app.obras.infrastructure.relatorio_pdf import RenderizadorWeasyPrint

    no_disco = tmp_path / "x.png"
    no_disco.write_bytes(_imagem("PNG", (10, 10)))
    embutida = "data:image/png;base64," + __import__("base64").b64encode(_imagem("PNG", (10, 10))).decode()
    html = f'<img src="file://{no_disco}"><img src="http://127.0.0.1:1/x.png"><img src="{embutida}">'
    monkeypatch.setattr(RenderizadorWeasyPrint, "html", lambda self, conteudo: html)

    pdf = RenderizadorWeasyPrint(rel.bucket).renderizar(None)

    assert sum(len(p.images) for p in PdfReader(BytesIO(pdf)).pages) == 1


# ── Plano: selo e logo ───────────────────────────────────────────────────────


@pytest.mark.parametrize("plano", ["free", "pro"])
def test_free_e_pro_saem_com_feito_com_nivelo_e_sem_logo(rel, plano):
    _plano(rel, plano)

    t = texto(relatorio(rel))

    assert "feito com Nivelo" in t and "Gerado em" in t


def test_construtora_sai_com_o_logo_e_sem_o_selo(rel):
    _plano(rel, "construtora")
    assert logo(rel).status_code == 200

    resp = relatorio(rel)

    t = texto(resp)
    assert "feito com Nivelo" not in t and "Gerado em" in t and "Construtora Horizonte" in t
    assert imagens(resp) == 1
    [evento] = [e for e in outbox(rel) if e["tipo"] == "relatorio.emitido"]
    assert evento["dados"]["com_logo"] == 1


def test_construtora_inadimplente_volta_ao_selo_e_perde_o_logo_no_pdf(rel):
    _plano(rel, "construtora")
    assert logo(rel).status_code == 200
    _plano(rel, "construtora", status="past_due")

    resp = relatorio(rel)

    assert "feito com Nivelo" in texto(resp) and imagens(resp) == 0


# ── Período ──────────────────────────────────────────────────────────────────


def test_periodo_acima_de_31_dias_responde_422_em_problem_details(rel):
    resp = relatorio(rel, de="2026-11-01", ate="2026-12-02")

    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["type"] == "https://nivelo/erros/periodo-do-relatorio-invalido"
    assert not [e for e in outbox(rel) if e["tipo"] == "relatorio.emitido"]


def test_data_final_antes_da_inicial_responde_422(rel):
    assert relatorio(rel, de="2026-11-10", ate="2026-11-01").status_code == 422


def test_periodo_sem_datas_responde_422(rel):
    resp = rel.client.get(f"/api/obras/{OBRA_A1}/relatorio", headers=DONO)
    assert resp.status_code == 422


# ── Tenancy (404) e papel (403) ──────────────────────────────────────────────


def test_obra_de_outra_empresa_responde_404_e_e_auditada(rel):
    resp = relatorio(rel, obra=OBRA_B1)

    assert resp.status_code == 404
    assert rel.nomes.pedidos == []  # nada é montado antes da conferência da obra
    tipos = [e["acao"] for e in rel.eventos]
    assert "recurso.nao_encontrado_outro_tenant" in tipos


def test_dono_de_b_nao_ve_a_obra_de_a(rel):
    assert relatorio(rel, quem=DONO_DE_B).status_code == 404


def test_encarregado_e_cliente_so_tem_relatorio_das_obras_em_que_sao_membros(rel):
    assert relatorio(rel, obra=OBRA_A2, quem=ENC).status_code == 404
    assert relatorio(rel, obra=OBRA_A1, quem=CLI).status_code == 404
    assert relatorio(rel, obra=OBRA_A1, quem=ENC).status_code == 200
    assert relatorio(rel, obra=OBRA_A2, quem=CLI).status_code == 200


def test_obra_inexistente_responde_404(rel):
    assert relatorio(rel, obra=str(uuid.uuid4())).status_code == 404


def test_token_sem_empresa_responde_403_no_relatorio(rel):
    assert relatorio(rel, quem=SEM_EMPRESA).status_code == 403


def test_sem_token_responde_401(rel):
    assert rel.client.get(f"/api/obras/{OBRA_A1}/relatorio", params=DEZEMBRO).status_code == 401
