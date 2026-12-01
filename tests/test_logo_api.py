"""Fase 18: logo da empresa que sai no relatório RDO, pela API, com JWT de verdade.

Só o dono mexe no logo (403 para os outros papéis); enviar exige o plano Construtora (402). O
storage é simulado em memória.
"""

import uuid
from io import BytesIO

import pytest
from conftest import EMPRESA_A
from test_diarios_api import CLI, DONO, DONO_DE_B, ENC
from test_diarios_api import ctx as ctx  # noqa: F401 - a fixture do diário (storage, relógio)

# Tenancy, papéis e plano: rodam também no PostgreSQL (tests/banco_de_teste.py)
pytestmark = pytest.mark.postgres


def _imagem(formato="JPEG", tamanho=(1600, 1200), cor=(200, 120, 40)):
    from PIL import Image

    saida = BytesIO()
    Image.new("RGB", tamanho, cor).save(saida, format=formato)
    return saida.getvalue()


class LogoNoStorage:
    """O bucket em memória para o logo e a leitura das fotos pelo renderizador."""

    def __init__(self, fotos):
        self.fotos = fotos  # o StorageFalso dos diários: as chaves das fotos confirmadas
        self.objetos = {}
        self.apagados = []

    def enviar(self, chave, dados, content_type):
        self.objetos[chave] = dados

    def ler(self, chave):
        if chave in self.objetos:
            return self.objetos[chave]
        return _imagem() if chave in self.fotos.objetos else None

    def url_para_ler(self, chave, validade_s):
        return f"/storage/bucket/{chave}?X-Amz-Expires={validade_s}&X-Amz-Signature=get"

    def apagar(self, chave):
        self.objetos.pop(chave, None)
        self.apagados.append(chave)


def _plano(ctx, plano, status="active"):
    from app.assinaturas.infrastructure.modelos import AssinaturaModel
    from app.shared.infrastructure.tenancy import sem_tenant

    db = ctx.SessionLocal()
    with sem_tenant(db, "carga dos dados de teste"):
        db.merge(AssinaturaModel(empresa_id=uuid.UUID(EMPRESA_A), plano=plano, status=status))
        db.commit()
    db.close()


def logo(ctx, quem=DONO, dados=None, nome="logo.png"):
    dados = _imagem("PNG", (900, 300)) if dados is None else dados
    return ctx.client.put("/api/empresa/logo", files={"arquivo": (nome, dados, "image/png")}, headers=quem)


@pytest.fixture
def lg(ctx):  # noqa: F811 - a fixture importada de test_diarios_api
    from app.main import app
    from app.obras.api import dependencias

    ctx.bucket = LogoNoStorage(ctx.storage)
    app.dependency_overrides[dependencias.armazenamento_do_logo] = lambda: ctx.bucket
    yield ctx
    app.dependency_overrides.pop(dependencias.armazenamento_do_logo, None)


@pytest.mark.parametrize("plano", ["free", "pro"])
def test_logo_fora_do_construtora_responde_402(lg, plano):
    _plano(lg, plano)

    resp = logo(lg)

    assert resp.status_code == 402
    corpo = resp.json()
    assert corpo["type"] == "https://nivelo/erros/plano-recurso-indisponivel"
    assert corpo["plano_atual"] == plano and corpo["plano_sugerido"] == "construtora"
    assert lg.bucket.objetos == {}


def test_dono_envia_troca_ve_e_apaga_o_logo(lg):
    _plano(lg, "construtora")

    primeiro = logo(lg)
    assert primeiro.status_code == 200, primeiro.text
    [chave] = lg.bucket.objetos
    assert chave.startswith(f"empresas/{EMPRESA_A}/logo/") and chave.endswith(".png")
    assert primeiro.json()["url"].startswith(f"/storage/bucket/{chave}?")

    from PIL import Image

    with Image.open(BytesIO(lg.bucket.objetos[chave])) as img:
        assert img.format == "PNG" and img.size == (600, 200)

    assert logo(lg, dados=_imagem("JPEG", (400, 400)), nome="novo.jpg").status_code == 200
    assert chave in lg.bucket.apagados and len(lg.bucket.objetos) == 1
    assert lg.client.get("/api/empresa/logo", headers=DONO).status_code == 200

    assert lg.client.delete("/api/empresa/logo", headers=DONO).status_code == 204
    assert lg.client.get("/api/empresa/logo", headers=DONO).status_code == 404
    assert lg.bucket.objetos == {}


def test_logo_que_nao_e_imagem_responde_415(lg):
    _plano(lg, "construtora")
    assert logo(lg, dados=b"%PDF-1.4 nao sou imagem").status_code == 415
    assert logo(lg, dados=b"").status_code == 400


def test_logo_maior_que_2_mb_responde_413(lg):
    _plano(lg, "construtora")
    assert logo(lg, dados=b"\x89PNG" + b"0" * (2 * 1024 * 1024)).status_code == 413


@pytest.mark.parametrize("quem", [ENC, CLI])
def test_so_o_dono_mexe_no_logo(lg, quem):
    _plano(lg, "construtora")

    assert logo(lg, quem=quem).status_code == 403
    assert lg.client.get("/api/empresa/logo", headers=quem).status_code == 403
    assert lg.client.delete("/api/empresa/logo", headers=quem).status_code == 403
    assert lg.bucket.objetos == {}


def test_logo_de_uma_empresa_nao_aparece_para_a_outra(lg):
    _plano(lg, "construtora")
    assert logo(lg).status_code == 200

    assert lg.client.get("/api/empresa/logo", headers=DONO_DE_B).status_code == 404
