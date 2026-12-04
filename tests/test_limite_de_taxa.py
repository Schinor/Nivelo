"""Fase 19 (ADR 019): rate limit nas rotas públicas de conta, com 429 em Problem Details e
Retry-After. O auth-service é simulado: aqui só importa o que a API deixa passar."""

import pytest
from fastapi import HTTPException
from test_backend_proxy import setup_api_app


@pytest.fixture
def api(monkeypatch):
    app, _, _, TestClient = setup_api_app()
    chamadas = []

    async def auth_falso(method, path, **kw):
        chamadas.append(path)
        if path == "/login" and kw["data"]["password"] != "certa":
            raise HTTPException(status_code=401, detail="E-mail ou senha incorretos")
        if path == "/login":
            return {"access_token": "t", "token_type": "bearer", "user": {"id": 1, "nome": "A", "email": "a@a.com"}}
        if path == "/cadastro":
            return {
                "usuario": {"id": 1, "nome": "Ana", "email": "a@exemplo.com"},
                "empresa": {"id": "0190f3a0-0000-7000-8000-00000000000a", "nome": "Ana", "tipo_pessoa": "PF"},
                "papel": "dono",
            }
        if path == "/convites/aceitar":
            raise HTTPException(status_code=400, detail="Convite inválido")
        return {"message": "ok"}

    async def nada(*a, **kw):
        return None

    monkeypatch.setattr("app.routes.auth.forward_request", auth_falso)
    monkeypatch.setattr("app.obras.api.convites.forward_request", auth_falso)
    monkeypatch.setattr("app.clients.log_client.registrar", nada)
    cliente = TestClient(app)
    cliente.chamadas = chamadas
    return cliente


def _login(api, email="a@exemplo.com", senha="errada", ip=None):
    headers = {"X-Forwarded-For": ip} if ip else {}
    return api.post("/api/auth/login", data={"username": email, "password": senha}, headers=headers)


def _confere_429(resp):
    assert resp.status_code == 429
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["type"] == "https://nivelo/erros/muitas-requisicoes"
    assert 1 <= int(resp.headers["retry-after"]) <= 60 * 60


def test_dez_senhas_erradas_no_mesmo_email_travam_o_email_sem_consultar_a_senha(api):
    for _ in range(10):
        assert _login(api).status_code == 401

    bloqueado = _login(api, senha="certa")

    _confere_429(bloqueado)
    assert api.chamadas.count("/login") == 10  # a 11ª nem chega ao auth-service
    assert _login(api, email="outra@exemplo.com", senha="certa").status_code == 200


def test_login_certo_esquece_as_falhas_do_email(api):
    for _ in range(9):
        _login(api)
    assert _login(api, senha="certa").status_code == 200
    for _ in range(9):
        assert _login(api).status_code == 401


def test_vinte_falhas_do_mesmo_ip_em_varios_emails_travam_o_ip(api):
    for i in range(20):
        assert _login(api, email=f"p{i}@exemplo.com").status_code == 401

    _confere_429(_login(api, email="nova@exemplo.com", senha="certa"))


def test_email_em_maiusculas_conta_como_o_mesmo(api):
    for i in range(10):
        _login(api, email="A@Exemplo.com" if i % 2 else "a@exemplo.com")
    _confere_429(_login(api, email=" a@EXEMPLO.com "))


def test_cadastro_aceita_cinco_por_hora_do_mesmo_ip(api):
    corpo = {"nome": "Ana", "email": "a@exemplo.com", "senha": "senha123", "empresa_nome": "Ana", "aceita_termos": True}
    for _ in range(5):
        assert api.post("/api/auth/cadastro", json=corpo).status_code == 201

    _confere_429(api.post("/api/auth/cadastro", json=corpo))
    assert api.chamadas.count("/cadastro") == 5


def test_esqueci_a_senha_aceita_cinco_a_cada_quinze_minutos(api):
    for _ in range(5):
        assert api.post("/api/auth/forgot-password", json={"email": "a@exemplo.com"}).status_code == 200
    _confere_429(api.post("/api/auth/forgot-password", json={"email": "b@exemplo.com"}))


def test_redefinir_senha_aceita_dez_a_cada_quinze_minutos(api):
    corpo = {"token": "t" * 40, "nova_senha": "senha-nova-1"}
    for _ in range(10):
        assert api.post("/api/auth/reset-password", json=corpo).status_code != 429
    _confere_429(api.post("/api/auth/reset-password", json=corpo))


def test_aceite_de_convite_aceita_dez_tentativas_a_cada_quinze_minutos(api):
    for _ in range(10):
        assert api.post("/api/convites/aceitar", json={"token": "x" * 43}).status_code == 400
    _confere_429(api.post("/api/convites/aceitar", json={"token": "x" * 43}))


def test_x_forwarded_for_de_fora_nao_troca_o_ip(api):
    """A aplicação nunca lê o X-Forwarded-For: só o uvicorn, e só de um proxy confiável
    (FORWARDED_ALLOW_IPS). Na VPS o Caddy sobrescreve o cabeçalho com o IP real."""
    for i in range(20):
        _login(api, email=f"p{i}@exemplo.com", ip=f"10.0.0.{i}")
    _confere_429(_login(api, email="nova@exemplo.com", senha="certa", ip="10.0.0.99"))
