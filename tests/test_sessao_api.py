"""Sessão na API (ADR 018): o refresh mora num cookie HttpOnly e a API confere o Origin.

O auth-service é simulado: aqui o assunto é o que a API faz com o cookie. A rotação, o reuso e a
revogação estão em test_auth_service.py.
"""

import pytest
from fastapi import HTTPException
from test_backend_proxy import setup_api_app

ORIGEM = "http://localhost:8000"
TOKEN = {"access_token": "acesso", "token_type": "bearer", "user": {"id": 7, "nome": "Ana", "email": "a@x.com"}}


@pytest.fixture
def api(monkeypatch):
    app, _, current_user, TestClient = setup_api_app()
    from app.core.config import settings

    monkeypatch.setattr(settings, "FRONTEND_URL", ORIGEM)
    chamadas = []

    async def auth_service(method, path, json_data=None, data=None, headers=None, **kw):
        chamadas.append({"path": path, "json": json_data, "headers": headers or {}})
        if path == "/refresh" and json_data["refresh_token"] == "refresh-velho-reusado":
            raise HTTPException(status_code=401, detail="Sessão expirada")
        if path == "/logout":
            return {"usuario_id": 7}
        return {**TOKEN, "refresh_token": f"refresh-novo-{len(chamadas)}"}

    monkeypatch.setattr("app.routes.auth.forward_request", auth_service)
    monkeypatch.setattr("app.routes.auth.log_client.registrar", lambda *a, **k: _nada())
    client = TestClient(app, base_url=ORIGEM)
    return client, chamadas, app, current_user


async def _nada():
    return None


def _set_cookie(resp):
    return resp.headers.get("set-cookie", "")


def test_login_poe_o_refresh_num_cookie_httponly_secure_strict_e_tira_do_corpo(api):
    client, chamadas, _, _ = api
    resp = client.post(
        "/api/auth/login", data={"username": "a@x.com", "password": "x"}, headers={"User-Agent": "Celular do Jose"}
    )
    assert resp.status_code == 200
    assert "refresh_token" not in resp.json() and resp.json()["access_token"] == "acesso"
    cookie = _set_cookie(resp)
    assert cookie.startswith("nivelo_refresh=refresh-novo-1;")
    for atributo in ("HttpOnly", "Secure", "SameSite=strict", "Path=/api/auth", "Max-Age=2592000"):
        assert atributo.lower() in cookie.lower(), atributo
    assert chamadas[0]["headers"]["x-cliente-user-agent"] == "Celular do Jose"


def test_refresh_sem_origin_ou_de_outra_origem_e_recusado(api):
    client, chamadas, _, _ = api
    client.cookies.set("nivelo_refresh", "refresh-1", path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 403
    assert client.post("/api/auth/refresh", headers={"Origin": "https://ataque.exemplo.com"}).status_code == 403
    assert chamadas == []


def test_refresh_sem_cookie_e_401(api):
    client, chamadas, _, _ = api
    resp = client.post("/api/auth/refresh", headers={"Origin": ORIGEM})
    assert resp.status_code == 401 and chamadas == []


def test_refresh_gira_o_cookie(api, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "COOKIE_SEGURO", False)  # o TestClient fala HTTP
    client, chamadas, _, _ = api
    resp = client.post("/api/auth/refresh", headers={"Origin": ORIGEM, "Cookie": "nivelo_refresh=refresh-1"})
    assert resp.status_code == 200 and resp.json()["access_token"] == "acesso"
    assert "refresh_token" not in resp.json()
    assert chamadas[-1]["json"] == {"refresh_token": "refresh-1"}
    assert _set_cookie(resp).startswith("nivelo_refresh=refresh-novo-1;")


def test_refresh_recusado_apaga_o_cookie_e_responde_problem_details(api):
    client, _, _, _ = api
    resp = client.post(
        "/api/auth/refresh", headers={"Origin": ORIGEM, "Cookie": "nivelo_refresh=refresh-velho-reusado"}
    )
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["type"] == "https://nivelo/erros/sessao-expirada"
    cookie = _set_cookie(resp)
    assert cookie.startswith('nivelo_refresh="";') and "Max-Age=0" in cookie


def test_logout_revoga_a_familia_e_apaga_o_cookie(api):
    from test_backend_proxy import _usuario

    client, chamadas, app, current_user = api
    assert client.post("/api/auth/logout").status_code == 401  # exige o JWT

    app.dependency_overrides[current_user] = lambda: _usuario(7, "dono")
    resp = client.post("/api/auth/logout", headers={"Cookie": "nivelo_refresh=refresh-1"})
    assert resp.status_code == 204
    assert chamadas[-1] == {"path": "/logout", "json": {"refresh_token": "refresh-1"}, "headers": {}}
    assert "Max-Age=0" in _set_cookie(resp)


def test_troca_de_empresa_leva_o_refresh_do_cookie_e_guarda_o_novo(api):
    client, chamadas, _, _ = api
    empresa = "0190f3a0-0000-7000-8000-00000000000b"
    resp = client.post(
        "/api/auth/empresa-ativa",
        json={"empresa_id": empresa},
        headers={"Authorization": "Bearer acesso", "Cookie": "nivelo_refresh=refresh-1"},
    )
    assert resp.status_code == 200 and "refresh_token" not in resp.json()
    assert chamadas[-1]["json"] == {"empresa_id": empresa, "refresh_token": "refresh-1"}
    assert chamadas[-1]["headers"]["authorization"] == "Bearer acesso"
    assert _set_cookie(resp).startswith("nivelo_refresh=refresh-novo-1;")
    assert client.post("/api/auth/empresa-ativa", json={"empresa_id": empresa}).status_code == 401
