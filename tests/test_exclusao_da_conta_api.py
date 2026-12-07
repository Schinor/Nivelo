"""Fase 19 (ADR 019): a pessoa exclui a própria conta pela API. O auth-service é falso: aqui
importa a ordem (o auth-service decide primeiro) e o que a API apaga depois."""

import pytest
from fastapi import HTTPException
from test_obras_api import tk

EMPRESA = "0190f3a0-0000-7000-8000-00000000000a"
PESSOA = tk(7, EMPRESA, "encarregado")


@pytest.fixture
def conta(obras_ctx, monkeypatch):
    from app.models.perfil import Perfil

    db = obras_ctx.SessionLocal()
    db.add(Perfil(usuario_id=7, bio="Encarregado", foto_key="avatars/7/foto.webp", foto_bytes=1000))
    db.add(Perfil(usuario_id=8, bio="Outra pessoa", foto_key="avatars/8/foto.webp", foto_bytes=1000))
    db.commit()
    db.close()

    obras_ctx.pedidos, obras_ctx.apagadas, obras_ctx.recusa = [], [], None

    async def auth_falso(method, path, **kw):
        obras_ctx.pedidos.append((method, path, kw.get("json_data")))
        if obras_ctx.recusa:
            raise HTTPException(*obras_ctx.recusa)
        return None

    monkeypatch.setattr("app.routes.auth.forward_request", auth_falso)
    monkeypatch.setattr("app.routes.auth.storage.apagar_objeto", obras_ctx.apagadas.append)
    return obras_ctx


def _excluir(ctx, senha="senha123", quem=PESSOA):
    return ctx.client.request("DELETE", "/api/auth/me", json={"senha": senha}, headers=quem)


def _perfis(ctx):
    from app.models.perfil import Perfil

    db = ctx.SessionLocal()
    try:
        return sorted(p.usuario_id for p in db.query(Perfil))
    finally:
        db.close()


def test_conta_sai_com_o_perfil_e_a_foto_e_o_cookie_da_sessao(conta):
    resp = _excluir(conta)

    assert resp.status_code == 204
    assert conta.pedidos == [("DELETE", "/me", {"senha": "senha123"})]
    assert _perfis(conta) == [8]
    assert conta.apagadas == ["avatars/7/foto.webp"]
    assert "nivelo_refresh=" in resp.headers.get("set-cookie", "") and "Max-Age=0" in resp.headers["set-cookie"]
    [evento] = [e for e in conta.eventos if e["acao"] == "conta_excluida"]
    assert evento["usuario_id"] == 7 and "email" not in str(evento.get("detalhes"))


@pytest.mark.parametrize(
    ("status", "mensagem"),
    [(403, "Senha incorreta."), (409, "Você é a única pessoa dona de: Rocha. Exclua a empresa antes.")],
)
def test_recusa_do_auth_service_nao_apaga_nada_e_chega_em_problem_details(conta, status, mensagem):
    conta.recusa = (status, mensagem)

    resp = _excluir(conta)

    assert resp.status_code == status and resp.json()["detail"] == mensagem
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert _perfis(conta) == [7, 8] and conta.apagadas == []


def test_token_sem_empresa_tambem_exclui_a_propria_conta(conta):
    assert _excluir(conta, quem=tk(7, None, None)).status_code == 204


def test_sem_token_responde_401_e_sem_senha_422(conta):
    assert conta.client.request("DELETE", "/api/auth/me", json={"senha": "x"}).status_code == 401
    assert conta.client.request("DELETE", "/api/auth/me", json={}, headers=PESSOA).status_code == 422
    assert conta.pedidos == []
