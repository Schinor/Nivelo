import hashlib
import os
import sys
import uuid

# Define variáveis de ambiente para a suíte de testes
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["SECRET_KEY"] = "test_secret_key_12345678901234567890"
os.environ["ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "15"
os.environ["RESET_TOKEN_EXPIRE_MINUTES"] = "30"

# Adiciona caminhos
sys.path.insert(0, os.path.abspath("auth-service"))

from datetime import UTC, datetime, timedelta
from email import message_from_string

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.models.reset_token import ResetToken
from app.models.usuario import Usuario
from app.repositories import usuario_repo

# Banco de dados em memória exclusivo para a suite de testes automatizados
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

engine_test = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine_test)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)

# A suíte mistura os pacotes `app` da API e do auth-service no mesmo processo. Guardamos os
# módulos do auth-service agora e os recolocamos antes de cada teste, para que a ordem dos
# arquivos de teste não importe.
_MODULOS_DO_AUTH = {nome: mod for nome, mod in sys.modules.items() if nome == "app" or nome.startswith("app.")}
_RAIZ_AUTH = os.path.abspath("auth-service")


@pytest.fixture(autouse=True)
def _pacote_app_do_auth_service():
    for nome in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[nome]
    sys.modules.update(_MODULOS_DO_AUTH)
    if sys.path[0] != _RAIZ_AUTH:
        sys.path.insert(0, _RAIZ_AUTH)
    yield


@pytest.fixture
def emails_enviados(monkeypatch):
    """Substitui o envio SMTP e registra (to_email, token, user_name) de cada chamada."""
    enviados = []

    def fake_send(to_email, token, user_name="Usuário", **_):
        enviados.append({"to": to_email, "token": token, "nome": user_name})
        return True

    monkeypatch.setattr("app.routes.auth.send_password_reset_email", fake_send)
    return enviados


@pytest.fixture(autouse=True)
def _sem_log_service(monkeypatch):
    """Sem log-service nos testes: os eventos técnicos viram só log local (sem esperar timeout)."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "LOG_SERVICE_URL", "")


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine_test)
    yield
    Base.metadata.drop_all(bind=engine_test)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["db"] == "up"
    assert data["service"] == "auth-service"


def test_cadastro_e_login_usuario():
    # 1. Cadastro
    cad_resp = client.post(
        "/cadastro",
        json={
            "nome": "Allan Schinor",
            "email": "allan@exemplo.com",
            "senha": "senhaSegura123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )
    assert cad_resp.status_code == 201
    cad_data = cad_resp.json()["usuario"]
    assert cad_resp.json()["papel"] == "dono"
    assert cad_resp.json()["empresa"]["nome"] == "Empresa Teste"
    assert cad_data["nome"] == "Allan Schinor"
    assert cad_data["email"] == "allan@exemplo.com"
    assert cad_data["admin"] is False
    assert "role" not in cad_data and "permissions" not in cad_data
    user_id = cad_data["id"]

    # Cadastro duplicado deve falhar
    dup_resp = client.post(
        "/cadastro",
        json={
            "nome": "Allan 2",
            "email": "allan@exemplo.com",
            "senha": "senhaSegura123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )
    assert dup_resp.status_code == 409

    # 2. Login
    login_resp = client.post(
        "/login",
        data={"username": "allan@exemplo.com", "password": "senhaSegura123"},
    )
    assert login_resp.status_code == 200
    token_data = login_resp.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"
    token = token_data["access_token"]

    # 3. /me
    me_resp = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "allan@exemplo.com"
    assert me_resp.json()["admin"] is False
    assert user_id == me_resp.json()["id"]


@pytest.mark.parametrize(
    "extras",
    [{"papel": "admin"}, {"role": "admin"}, {"role": "encarregado", "papel": "cliente"}],
)
def test_cadastro_publico_ignora_papel_do_corpo_e_cria_dono(extras):
    email = f"cadastro-{abs(hash(str(extras)))}@exemplo.com"
    response = client.post(
        "/cadastro",
        json={
            "nome": "Quem Tenta",
            "email": email,
            "senha": "password123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
            **extras,
        },
    )

    assert response.status_code == 201
    assert response.json()["papel"] == "dono"
    data = response.json()["usuario"]
    assert data["admin"] is False


def test_permissao_exclusiva_admin():
    # 1. Usuário comum tentando acessar endpoint de admin status -> 403
    client.post(
        "/cadastro",
        json={
            "nome": "Comum",
            "email": "comum@exemplo.com",
            "senha": "password123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )
    user_token = client.post(
        "/login",
        data={"username": "comum@exemplo.com", "password": "password123"},
    ).json()["access_token"]

    denied = client.get("/admin/status", headers={"Authorization": f"Bearer {user_token}"})
    assert denied.status_code == 403

    # 2. Admin acessando endpoint exclusivo -> 200
    # Administradores são provisionados internamente, nunca pelo cadastro público.
    from app.core.admin import garantir_admin

    db = TestingSessionLocal()
    garantir_admin(db, "admin@exemplo.com", "adminSecret123")
    db.close()
    admin_token = client.post(
        "/login",
        data={"username": "admin@exemplo.com", "password": "adminSecret123"},
    ).json()["access_token"]

    allowed = client.get("/admin/status", headers={"Authorization": f"Bearer {admin_token}"})
    assert allowed.status_code == 200
    assert allowed.json()["admin_access"] is True


def test_fluxo_completo_esqueci_senha_e_redefinicao(emails_enviados):
    # 1. Cria usuário
    client.post(
        "/cadastro",
        json={
            "nome": "Usuario Teste",
            "email": "recuperar@exemplo.com",
            "senha": "senhaAntiga123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )

    # 2. Solicita recuperação para e-mail não cadastrado: resposta neutra e nenhum e-mail enviado
    fake_resp = client.post("/forgot-password", json={"email": "inexistente@exemplo.com"})
    assert fake_resp.status_code == 200
    assert emails_enviados == []

    # 3. Solicita recuperação para e-mail cadastrado: o token vai só por e-mail, nunca na resposta
    forgot_resp = client.post("/forgot-password", json={"email": "recuperar@exemplo.com"})
    assert forgot_resp.status_code == 200
    assert "token" not in forgot_resp.json()
    assert forgot_resp.json() == fake_resp.json()
    assert len(emails_enviados) == 1
    assert emails_enviados[0]["to"] == "recuperar@exemplo.com"
    token = emails_enviados[0]["token"]
    assert token

    # 4. Valida token antes do uso
    val_resp = client.get(f"/validate-reset-token/{token}")
    assert val_resp.status_code == 200
    assert val_resp.json()["valid"] is True
    assert val_resp.json()["email"] == "recuperar@exemplo.com"

    # 5. Redefine a senha com sucesso
    reset_resp = client.post(
        "/reset-password",
        json={"token": token, "nova_senha": "novaSenhaSuperSegura456"},
    )
    assert reset_resp.status_code == 200
    assert "sucesso" in reset_resp.json()["message"].lower()

    # 6. Login com senha antiga deve falhar (401)
    fail_login = client.post(
        "/login",
        data={"username": "recuperar@exemplo.com", "password": "senhaAntiga123"},
    )
    assert fail_login.status_code == 401

    # 7. Login com nova senha deve suceder (200)
    ok_login = client.post(
        "/login",
        data={"username": "recuperar@exemplo.com", "password": "novaSenhaSuperSegura456"},
    )
    assert ok_login.status_code == 200


def test_negativo_reuso_de_token(emails_enviados):
    client.post(
        "/cadastro",
        json={
            "nome": "Reuso Teste",
            "email": "reuso@exemplo.com",
            "senha": "senhaOriginal123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )
    client.post("/forgot-password", json={"email": "reuso@exemplo.com"})
    token = emails_enviados[0]["token"]

    r1 = client.post("/reset-password", json={"token": token, "nova_senha": "novaSenha123"})
    assert r1.status_code == 200

    r2 = client.post("/reset-password", json={"token": token, "nova_senha": "outraSenha123"})
    assert r2.status_code == 400
    assert "já foi utilizado" in r2.json()["detail"].lower()


def test_reset_token_guardado_so_como_hash_sha256(emails_enviados):
    client.post(
        "/cadastro",
        json={
            "nome": "Hash",
            "email": "hash@exemplo.com",
            "senha": "senhaOriginal123",
            "aceita_termos": True,
            "empresa_nome": "Empresa",
        },
    )
    client.post("/forgot-password", json={"email": "hash@exemplo.com"})
    token = emails_enviados[0]["token"]

    db = TestingSessionLocal()
    try:
        usuario = usuario_repo.get_by_email(db, "hash@exemplo.com")
        registro = db.query(ResetToken).filter(ResetToken.usuario_id == usuario.id).one()
        assert registro.token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert token not in registro.token_hash
        assert not hasattr(registro, "token")
    finally:
        db.close()

    # O próprio hash não serve como token: quem lê o banco não redefine a senha
    roubado = client.post("/reset-password", json={"token": registro.token_hash, "nova_senha": "invasor123"})
    assert roubado.status_code == 400
    assert client.post("/reset-password", json={"token": token, "nova_senha": "novaSenha123"}).status_code == 200


def test_negativo_token_expirado():
    db = TestingSessionLocal()
    cad_resp = client.post(
        "/cadastro",
        json={
            "nome": "Expirado Teste",
            "email": "expirado@exemplo.com",
            "senha": "senhaOriginal123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )
    user_id = cad_resp.json()["usuario"]["id"]

    token_expirado_str = "token_expirado_de_teste_12345"
    db_token = ResetToken(
        token_hash=hashlib.sha256(token_expirado_str.encode()).hexdigest(),
        usuario_id=user_id,
        criado_em=datetime.now(UTC) - timedelta(minutes=45),
        expira_em=datetime.now(UTC) - timedelta(minutes=15),
        usado=False,
    )
    db.add(db_token)
    db.commit()
    db.close()

    val_resp = client.get(f"/validate-reset-token/{token_expirado_str}")
    assert val_resp.json()["valid"] is False

    reset_resp = client.post(
        "/reset-password",
        json={"token": token_expirado_str, "nova_senha": "novaSenhaExpirada123"},
    )
    assert reset_resp.status_code == 400
    assert "expirou" in reset_resp.json()["detail"].lower()


def test_negativo_token_inexistente():
    reset_resp = client.post(
        "/reset-password",
        json={"token": "token_que_nunca_existiu_999", "nova_senha": "senhaQualquer123"},
    )
    assert reset_resp.status_code == 400
    assert "inválido" in reset_resp.json()["detail"].lower()


def test_forgot_password_falha_de_envio_mantem_resposta_neutra(monkeypatch):
    client.post(
        "/cadastro",
        json={
            "nome": "Falha Smtp",
            "email": "falha@exemplo.com",
            "senha": "senhaOriginal123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )

    from app.core import email as email_mod

    class SmtpFora:
        def __init__(self, *a, **k):
            raise ConnectionError("SMTP indisponível")

    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(email_mod.smtplib, "SMTP", SmtpFora)

    resp = client.post("/forgot-password", json={"email": "falha@exemplo.com"})
    assert resp.status_code == 200
    assert "token" not in resp.json()


def test_forgot_password_limita_solicitacoes_por_usuario(emails_enviados):
    from app.core.config import settings

    client.post(
        "/cadastro",
        json={
            "nome": "Spam Teste",
            "email": "spam@exemplo.com",
            "senha": "senhaOriginal123",
            "aceita_termos": True,
            "empresa_nome": "Empresa Teste",
        },
    )

    for _ in range(settings.RESET_REQUEST_LIMIT + 2):
        resp = client.post("/forgot-password", json={"email": "spam@exemplo.com"})
        assert resp.status_code == 200

    assert len(emails_enviados) == settings.RESET_REQUEST_LIMIT


def test_email_sem_smtp_configurado_falha_explicitamente(monkeypatch):
    from app.core import email as email_mod

    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "")
    monkeypatch.setattr(email_mod.settings, "EMAIL_LOG_LINK_WITHOUT_SMTP", False)

    # Sem SMTP e fora do modo dev: não levanta erro (não derruba a requisição), devolve False
    assert email_mod.send_password_reset_email("a@exemplo.com", "tok", "Fulano") is False

    monkeypatch.setattr(email_mod.settings, "EMAIL_LOG_LINK_WITHOUT_SMTP", True)
    assert email_mod.send_password_reset_email("a@exemplo.com", "tok", "Fulano") is True


def test_email_escapa_html_no_nome_do_usuario(monkeypatch):
    from app.core import email as email_mod

    capturado = {}

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            pass

        def login(self, *a):
            pass

        def sendmail(self, frm, to, msg):
            capturado["msg"] = msg

    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(email_mod.settings, "SMTP_USERNAME", "api")
    monkeypatch.setattr(email_mod.settings, "SMTP_PASSWORD", "segredo")
    monkeypatch.setattr(email_mod.smtplib, "SMTP", FakeSMTP)

    assert email_mod.send_password_reset_email("a@exemplo.com", "tok", "<script>x</script>") is True
    # O corpo MIME é base64: decodifica cada parte antes de checar
    mensagem = message_from_string(capturado["msg"])
    html_parte = next(p for p in mensagem.walk() if p.get_content_type() == "text/html")
    corpo = html_parte.get_payload(decode=True).decode("utf-8")
    assert "&lt;script&gt;" in corpo
    assert "<script>" not in corpo


class _SmtpGravado:
    """SMTP falso que registra o que o adaptador fez em cada conexão."""

    conexoes: list = []

    def __init__(self, host, porta, timeout=None):
        self.registro = {"host": host, "porta": porta, "starttls": False, "login": None, "envios": []}
        _SmtpGravado.conexoes.append(self.registro)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        self.registro["starttls"] = True

    def login(self, usuario, senha):
        self.registro["login"] = (usuario, senha)

    def sendmail(self, remetente, destinatarios, msg):
        self.registro["envios"].append((remetente, destinatarios, msg))


def test_adaptador_smtp_sem_login_nem_starttls_como_no_mailpit(monkeypatch):
    from app.core import email as email_mod

    _SmtpGravado.conexoes = []
    monkeypatch.setattr(email_mod.smtplib, "SMTP", _SmtpGravado)
    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "mailpit")
    monkeypatch.setattr(email_mod.settings, "SMTP_PORT", 1025)
    monkeypatch.setattr(email_mod.settings, "SMTP_USERNAME", "")
    monkeypatch.setattr(email_mod.settings, "SMTP_STARTTLS", False)
    monkeypatch.setattr(email_mod.settings, "EMAIL_FROM", "nao-responda@nivelo.test")

    assert email_mod.send_convite_email("ze@exemplo.com", "tok", "Rocha", "encarregado", "Ana") is True
    (conexao,) = _SmtpGravado.conexoes
    assert (conexao["host"], conexao["porta"]) == ("mailpit", 1025)
    assert conexao["starttls"] is False and conexao["login"] is None
    remetente, destinatarios, _ = conexao["envios"][0]
    assert remetente == "nao-responda@nivelo.test" and destinatarios == ["ze@exemplo.com"]


def test_adaptador_smtp_com_starttls_e_login_como_no_relay_de_producao(monkeypatch):
    from app.core import email as email_mod

    _SmtpGravado.conexoes = []
    monkeypatch.setattr(email_mod.smtplib, "SMTP", _SmtpGravado)
    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "smtp-relay.exemplo.com")
    monkeypatch.setattr(email_mod.settings, "SMTP_PORT", 587)
    monkeypatch.setattr(email_mod.settings, "SMTP_USERNAME", "conta")
    monkeypatch.setattr(email_mod.settings, "SMTP_PASSWORD", "chave")
    monkeypatch.setattr(email_mod.settings, "SMTP_STARTTLS", True)

    assert email_mod.send_aviso_de_inadimplencia_email("dono@exemplo.com", "Rocha") is True
    (conexao,) = _SmtpGravado.conexoes
    assert conexao["starttls"] is True and conexao["login"] == ("conta", "chave")


def _criar_e_logar(email, admin=False, senha="password123"):
    db = TestingSessionLocal()
    user = usuario_repo.create(db, nome="User Teste", email=email, senha=senha)
    if admin:
        user.admin_plataforma = True
        db.commit()
    user_id = user.id
    db.close()
    token = client.post("/login", data={"username": email, "password": senha}).json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


def test_gestao_de_usuarios_exige_admin():
    alvo_id, _ = _criar_e_logar("alvo@exemplo.com")
    _, comum = _criar_e_logar("dono-gestao@exemplo.com")

    assert client.get("/users", headers=comum).status_code == 403
    assert client.delete(f"/users/{alvo_id}", headers=comum).status_code == 403
    assert client.delete(f"/users/{alvo_id}").status_code == 401


def test_admin_remove_usuario_e_nao_age_sobre_si_mesmo(emails_enviados):
    alvo_id, _ = _criar_e_logar("remover@exemplo.com")
    admin_id, admin = _criar_e_logar("admin-remove@exemplo.com", admin=True)

    # Token de recuperação pendente e ajuste individual não impedem a remoção
    client.post("/forgot-password", json={"email": "remover@exemplo.com"})

    assert client.delete(f"/users/{alvo_id}", headers=admin).status_code == 204
    assert client.get(f"/users/{alvo_id}", headers=admin).status_code == 404
    assert client.delete(f"/users/{alvo_id}", headers=admin).status_code == 404

    assert client.delete(f"/users/{admin_id}", headers=admin).status_code == 400

    ids = [u["id"] for u in client.get("/users", headers=admin).json()]
    assert alvo_id not in ids and admin_id in ids


# ── Rotas internas chamadas pela API ──

TOKEN_INTERNO = "token-interno-de-teste"


@pytest.fixture
def interno(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AUTH_INTERNAL_TOKEN", TOKEN_INTERNO)
    return {"X-Internal-Token": TOKEN_INTERNO}


def test_aviso_de_inadimplencia_exige_o_token_interno(interno):
    corpo = {"empresa_id": "0190f3a0-0000-7000-8000-00000000000a"}
    assert client.post("/internal/avisos/inadimplencia", json=corpo).status_code == 401
    errado = {"X-Internal-Token": "errado"}
    assert client.post("/internal/avisos/inadimplencia", json=corpo, headers=errado).status_code == 401


def test_contas_do_painel_exigem_o_token_interno(interno):
    assert client.get("/internal/metricas/contas").status_code == 401
    assert client.get("/internal/metricas/contas", headers={"X-Internal-Token": "errado"}).status_code == 401


def test_contas_do_painel_trazem_so_vinculos_ativos_e_nenhum_email(interno):
    from app.models.empresa import Vinculo

    cadastro = _cadastrar("painel-dono@exemplo.com", empresa="Painel Obras").json()
    empresa_id = cadastro["empresa"]["id"]
    saiu_id, _ = _criar_e_logar("painel-saiu@exemplo.com")
    _, _ = _criar_e_logar("painel-admin@exemplo.com", admin=True)
    db = TestingSessionLocal()
    db.add(Vinculo(usuario_id=saiu_id, empresa_id=uuid.UUID(empresa_id), papel="encarregado", ativo=False))
    db.commit()
    db.close()

    resp = client.get("/internal/metricas/contas", headers=interno)

    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    [empresa] = [e for e in corpo["empresas"] if e["id"] == empresa_id]
    assert empresa["nome"] == "Painel Obras" and saiu_id not in empresa["usuario_ids"]
    assert len(empresa["usuario_ids"]) == 1
    assert any(u["admin"] for u in corpo["usuarios"])
    assert "@" not in resp.text


def test_nomes_da_empresa_exigem_o_token_interno(interno):
    url = "/internal/empresas/0190f3a0-0000-7000-8000-00000000000a/nomes"
    assert client.get(url).status_code == 401
    assert client.get(url, headers={"X-Internal-Token": "errado"}).status_code == 401


def test_nomes_da_empresa_trazem_quem_saiu_da_equipe_e_nenhum_email(interno):
    from app.models.empresa import Vinculo

    cadastro = _cadastrar("nomes-dono@exemplo.com", empresa="Nomes Obras").json()
    empresa_id = cadastro["empresa"]["id"]
    saiu_id, _ = _criar_e_logar("nomes-saiu@exemplo.com")
    de_fora_id, _ = _criar_e_logar("nomes-de-fora@exemplo.com")
    db = TestingSessionLocal()
    db.add(Vinculo(usuario_id=saiu_id, empresa_id=uuid.UUID(empresa_id), papel="encarregado", ativo=False))
    db.commit()
    db.close()

    resp = client.get(f"/internal/empresas/{empresa_id}/nomes", headers=interno)

    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    ids = {p["id"] for p in corpo["pessoas"]}
    assert corpo["nome"] == "Nomes Obras" and saiu_id in ids and de_fora_id not in ids and len(ids) == 2
    assert "@" not in resp.text


def test_nomes_de_empresa_inexistente_respondem_404(interno):
    resp = client.get("/internal/empresas/0190f3a0-0000-7000-8000-0000000000ff/nomes", headers=interno)
    assert resp.status_code == 404


def test_rotas_internas_desligadas_sem_token_configurado(monkeypatch, interno):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AUTH_INTERNAL_TOKEN", "")
    corpo = {"empresa_id": "0190f3a0-0000-7000-8000-00000000000a"}
    assert client.post("/internal/avisos/inadimplencia", json=corpo, headers=interno).status_code == 503


def test_aviso_de_inadimplencia_vai_so_para_os_donos_da_empresa(monkeypatch, interno):
    from types import SimpleNamespace

    from app.repositories import identidade_repo
    from app.routes import internos

    enviados = []
    monkeypatch.setattr(
        internos, "send_aviso_de_inadimplencia_email", lambda email, nome, **_: enviados.append((email, nome)) or True
    )
    empresa = SimpleNamespace(nome="Construtora X")
    equipe = [
        (SimpleNamespace(papel="dono", empresa=empresa), SimpleNamespace(id=1, email="dono@x.com")),
        (SimpleNamespace(papel="encarregado", empresa=empresa), SimpleNamespace(id=2, email="enc@x.com")),
    ]
    monkeypatch.setattr(identidade_repo, "equipe", lambda db, empresa_id: equipe)

    resp = client.post(
        "/internal/avisos/inadimplencia", json={"empresa_id": "0190f3a0-0000-7000-8000-00000000000a"}, headers=interno
    )

    assert resp.json() == {"enviados": 1} and enviados == [("dono@x.com", "Construtora X")]


# ── Identidade por vínculo (Fase 3, ADR 004) ─────────────────────────────────


def _claims(token: str) -> dict:
    from jose import jwt

    return jwt.decode(token, os.environ["SECRET_KEY"], algorithms=["HS256"])


def _cadastrar(email, empresa="Rocha Reformas", **extras):
    corpo = {
        "nome": "Pessoa Teste",
        "email": email,
        "senha": "senha123",
        "empresa_nome": empresa,
        "aceita_termos": True,
        **extras,
    }
    return client.post("/cadastro", json=corpo)


def _logar(email, senha="senha123"):
    return client.post("/login", data={"username": email, "password": senha})


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_cadastro_cria_empresa_usuario_e_vinculo_dono_numa_transacao():
    from app.models.empresa import Empresa, Vinculo

    resp = _cadastrar("valdir@exemplo.com", "Rocha Reformas", tipo_pessoa="PJ", documento="12.345.678/0001-90")
    assert resp.status_code == 201
    corpo = resp.json()
    assert corpo["empresa"]["nome"] == "Rocha Reformas"
    assert corpo["empresa"]["tipo_pessoa"] == "PJ"
    assert corpo["empresa"]["documento"] == "12345678000190"  # só os dígitos

    db = TestingSessionLocal()
    vinculo = db.query(Vinculo).one()
    assert vinculo.usuario_id == corpo["usuario"]["id"] and vinculo.papel == "dono" and vinculo.ativo
    assert str(vinculo.empresa_id) == corpo["empresa"]["id"]
    assert db.query(Empresa).count() == 1
    db.close()


def test_cadastro_com_email_existente_orienta_a_criar_empresa_logado():
    _cadastrar("repetido@exemplo.com")
    resp = _cadastrar("repetido@exemplo.com", "Outra Empresa")
    assert resp.status_code == 409
    assert "/auth/empresas" in resp.json()["detail"]


@pytest.mark.parametrize(
    "tipo, documento",
    [("PF", "123"), ("PJ", "123.456.789-01"), ("PF", "12.345.678/0001-90")],
)
def test_documento_precisa_ter_os_digitos_do_tipo_de_pessoa(tipo, documento):
    resp = _cadastrar(f"doc-{tipo}-{len(documento)}@exemplo.com", tipo_pessoa=tipo, documento=documento)
    assert resp.status_code == 422


def test_documento_repetido_e_recusado_sem_criar_usuario():
    assert _cadastrar("a@exemplo.com", tipo_pessoa="PF", documento="123.456.789-01").status_code == 201
    resp = _cadastrar("b@exemplo.com", tipo_pessoa="PF", documento="12345678901")
    assert resp.status_code == 409
    assert _logar("b@exemplo.com").status_code == 401  # nada ficou pela metade


def test_login_traz_o_vinculo_no_token_e_no_contexto():
    cad = _cadastrar("dono@exemplo.com", "Construtora Horizonte").json()
    resp = _logar("dono@exemplo.com").json()

    claims = _claims(resp["access_token"])
    assert claims["sub"] == str(cad["usuario"]["id"])
    assert claims["empresa_id"] == cad["empresa"]["id"]
    assert claims["papel"] == "dono"
    assert claims["admin"] is False
    assert resp["contexto"] == {
        "empresa_id": cad["empresa"]["id"],
        "empresa_nome": "Construtora Horizonte",
        "papel": "dono",
    }


def _usuario_sem_vinculo(email="sem-vinculo@exemplo.com"):
    db = TestingSessionLocal()
    usuario_repo.create(db, nome="Sem Vínculo", email=email, senha="senha123")
    db.close()
    return _logar(email).json()


def test_usuario_sem_vinculo_recebe_token_sem_tenant():
    resp = _usuario_sem_vinculo()
    claims = _claims(resp["access_token"])
    assert claims["empresa_id"] is None and claims["papel"] is None
    assert resp["contexto"] is None

    token = resp["access_token"]
    assert client.get("/vinculos", headers=_auth(token)).json() == []


def test_token_sem_tenant_cria_empresa_e_recebe_token_com_ela_ativa():
    token = _usuario_sem_vinculo()["access_token"]
    resp = client.post("/empresas", json={"nome": "Minha Empresa", "tipo_pessoa": "PF"}, headers=_auth(token))

    assert resp.status_code == 201
    corpo = resp.json()
    claims = _claims(corpo["access_token"])
    assert claims["empresa_id"] == corpo["empresa"]["id"] and claims["papel"] == "dono"
    vinculos = client.get("/vinculos", headers=_auth(corpo["access_token"])).json()
    assert [(v["empresa_nome"], v["papel"], v["ativa"]) for v in vinculos] == [("Minha Empresa", "dono", True)]


def test_empresa_ativa_troca_de_empresa_e_recusa_empresa_alheia():
    cad = _cadastrar("multi@exemplo.com", "Empresa A").json()
    token_a = _logar("multi@exemplo.com").json()["access_token"]
    empresa_b = client.post("/empresas", json={"nome": "Empresa B"}, headers=_auth(token_a)).json()["empresa"]
    outra = _cadastrar("alheio@exemplo.com", "Empresa de Outro").json()["empresa"]

    troca = client.post("/empresa-ativa", json={"empresa_id": cad["empresa"]["id"]}, headers=_auth(token_a))
    assert troca.status_code == 200
    assert _claims(troca.json()["access_token"])["empresa_id"] == cad["empresa"]["id"]

    troca_b = client.post("/empresa-ativa", json={"empresa_id": empresa_b["id"]}, headers=_auth(token_a))
    assert _claims(troca_b.json()["access_token"])["empresa_id"] == empresa_b["id"]

    # Sem vínculo: 404, sem revelar que a empresa existe
    alheia = client.post("/empresa-ativa", json={"empresa_id": outra["id"]}, headers=_auth(token_a))
    assert alheia.status_code == 404


def test_login_escolhe_o_vinculo_mais_recente():
    _cadastrar("recente@exemplo.com", "Primeira")
    token = _logar("recente@exemplo.com").json()["access_token"]
    segunda = client.post("/empresas", json={"nome": "Segunda"}, headers=_auth(token)).json()["empresa"]
    assert _logar("recente@exemplo.com").json()["contexto"]["empresa_id"] == segunda["id"]


def test_vinculo_desativado_some_do_login_e_da_troca():
    from app.models.empresa import Vinculo

    cad = _cadastrar("desligado@exemplo.com", "Empresa X").json()
    token = _logar("desligado@exemplo.com").json()["access_token"]

    db = TestingSessionLocal()
    db.query(Vinculo).update({"ativo": False})
    db.commit()
    db.close()

    assert _logar("desligado@exemplo.com").json()["contexto"] is None
    assert client.get("/vinculos", headers=_auth(token)).json() == []
    troca = client.post("/empresa-ativa", json={"empresa_id": cad["empresa"]["id"]}, headers=_auth(token))
    assert troca.status_code == 403


def test_admin_criado_por_variavel_de_ambiente_e_idempotente():
    from app.core.admin import garantir_admin

    db = TestingSessionLocal()
    admin = garantir_admin(db, "Admin@Nivelo.app", "uma-senha-bem-longa")
    assert admin.admin_plataforma is True and admin.email == "admin@nivelo.app"
    # Reiniciar não troca a senha nem duplica
    garantir_admin(db, "admin@nivelo.app", "outra-senha-qualquer")
    db.close()
    assert _logar("admin@nivelo.app", "uma-senha-bem-longa").status_code == 200
    assert _logar("admin@nivelo.app", "outra-senha-qualquer").status_code == 401

    resp = _logar("admin@nivelo.app", "uma-senha-bem-longa").json()
    claims = _claims(resp["access_token"])
    assert claims["admin"] is True and claims["empresa_id"] is None
    assert resp["user"]["admin"] is True


def test_admin_promove_usuario_existente_e_recusa_senha_curta():
    from app.core.admin import garantir_admin

    _cadastrar("vira-admin@exemplo.com")
    db = TestingSessionLocal()
    assert garantir_admin(db, "vira-admin@exemplo.com", "senha-ignorada-123").admin_plataforma is True
    assert garantir_admin(db, "", "") is None
    with pytest.raises(ValueError):
        garantir_admin(db, "novo@exemplo.com", "curta")
    db.close()


def test_admin_da_plataforma_nao_cria_empresa():
    from app.core.admin import garantir_admin

    db = TestingSessionLocal()
    garantir_admin(db, "admin2@nivelo.app", "uma-senha-bem-longa")
    db.close()
    token = _logar("admin2@nivelo.app", "uma-senha-bem-longa").json()["access_token"]
    assert client.post("/empresas", json={"nome": "Indevida"}, headers=_auth(token)).status_code == 403


def test_conta_de_outro_usuario_so_para_admin_ou_api(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "AUTH_INTERNAL_TOKEN", "token-interno-de-teste")
    alvo_id, comum = _criar_e_logar("alvo-conta@exemplo.com")
    _, admin = _criar_e_logar("admin-conta@exemplo.com", admin=True)

    assert client.get(f"/users/{alvo_id}").status_code == 401
    assert client.get(f"/users/{alvo_id}", headers=comum).status_code == 403
    assert client.get(f"/users/{alvo_id}", headers=admin).status_code == 200
    assert client.get(f"/users/{alvo_id}", headers={"X-Internal-Token": "token-interno-de-teste"}).status_code == 200
    assert client.get(f"/users/{alvo_id}", headers={"X-Internal-Token": "errado"}).status_code == 401


def test_remover_usuario_leva_os_vinculos_junto():
    from app.models.empresa import Vinculo

    cad = _cadastrar("sai@exemplo.com").json()
    _, admin = _criar_e_logar("admin-sai@exemplo.com", admin=True)
    assert client.delete(f"/users/{cad['usuario']['id']}", headers=admin).status_code == 204

    db = TestingSessionLocal()
    assert db.query(Vinculo).count() == 0
    db.close()


def test_rotas_do_rbac_antigo_nao_existem_mais():
    _, admin = _criar_e_logar("admin-rbac@exemplo.com", admin=True)
    assert client.get("/roles").status_code == 404
    assert client.get("/permissions", headers=admin).status_code == 404
    assert client.put("/users/1/role", json={"role": "admin"}, headers=admin).status_code in (404, 405)


# ── Convites (Fase 3) ────────────────────────────────────────────────────────


@pytest.fixture
def convites_enviados(monkeypatch):
    enviados = []

    def fake_send(to_email, token, empresa_nome, papel, convidado_por, **_):
        enviados.append({"to": to_email, "token": token, "empresa": empresa_nome, "papel": papel})
        return True

    monkeypatch.setattr("app.routes.convites.send_convite_email", fake_send)
    return enviados


def _dono(email="dono-conv@exemplo.com", empresa="Rocha Reformas"):
    cad = _cadastrar(email, empresa).json()
    return cad, _auth(_logar(email).json()["access_token"])


OBRA = "0190f3a0-0000-7000-8000-0000000000a1"


def test_dono_convida_e_o_banco_guarda_so_o_hash(convites_enviados):
    from app.models.convite import Convite

    _, dono = _dono()
    resp = client.post(
        "/convites", json={"email": "Ze@Exemplo.com", "papel": "encarregado", "obra_id": OBRA}, headers=dono
    )
    assert resp.status_code == 201
    assert "token" not in resp.json()
    enviado = convites_enviados[-1]
    assert enviado["to"] == "ze@exemplo.com" and enviado["empresa"] == "Rocha Reformas"

    db = TestingSessionLocal()
    convite = db.query(Convite).one()
    assert convite.token_hash == hashlib.sha256(enviado["token"].encode()).hexdigest()
    assert enviado["token"] not in convite.token_hash
    validade = convite.expira_em - datetime.now(UTC).replace(tzinfo=None)
    assert timedelta(hours=71) < validade <= timedelta(hours=72)
    db.close()


def test_so_o_dono_convida(convites_enviados):
    cad, dono = _dono()
    client.post("/convites", json={"email": "enc@exemplo.com", "papel": "encarregado"}, headers=dono)
    aceite = client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Zé", "senha": "senha123", "aceita_termos": True},
    )
    assert aceite.status_code == 200
    encarregado = _auth(_logar("enc@exemplo.com").json()["access_token"])

    resp = client.post("/convites", json={"email": "x@exemplo.com", "papel": "cliente"}, headers=encarregado)
    assert resp.status_code == 403
    sem_tenant = _auth(_usuario_sem_vinculo("solto@exemplo.com")["access_token"])
    assert (
        client.post("/convites", json={"email": "x@exemplo.com", "papel": "cliente"}, headers=sem_tenant).status_code
        == 403
    )


def test_convite_nao_aceita_papel_de_dono(convites_enviados):
    _, dono = _dono()
    resp = client.post("/convites", json={"email": "x@exemplo.com", "papel": "dono"}, headers=dono)
    assert resp.status_code == 422


def test_aceite_cria_usuario_e_vinculo_e_devolve_a_obra(convites_enviados):
    from app.models.empresa import Vinculo

    cad, dono = _dono()
    client.post("/convites", json={"email": "cli@exemplo.com", "papel": "cliente", "obra_id": OBRA}, headers=dono)
    resp = client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Jorge", "senha": "senha123", "aceita_termos": True},
    )

    assert resp.status_code == 200
    corpo = resp.json()
    assert corpo["novo_usuario"] is True and corpo["papel"] == "cliente" and corpo["obra_id"] == OBRA
    assert corpo["empresa_id"] == cad["empresa"]["id"]
    login = _logar("cli@exemplo.com").json()
    assert login["contexto"]["papel"] == "cliente"

    db = TestingSessionLocal()
    assert db.query(Vinculo).filter_by(usuario_id=corpo["usuario_id"]).one().papel == "cliente"
    db.close()


def test_aceite_reaproveita_conta_existente_com_o_mesmo_email(convites_enviados):
    _cadastrar("ja-tenho@exemplo.com", "Minha Própria Empresa")
    _, dono = _dono()
    client.post("/convites", json={"email": "ja-tenho@exemplo.com", "papel": "encarregado"}, headers=dono)

    resp = client.post("/convites/aceitar", json={"token": convites_enviados[-1]["token"]})
    assert resp.status_code == 200
    assert resp.json()["novo_usuario"] is False
    # A senha continua a dela, e agora há dois vínculos
    token = _logar("ja-tenho@exemplo.com").json()["access_token"]
    assert sorted(v["papel"] for v in client.get("/vinculos", headers=_auth(token)).json()) == ["dono", "encarregado"]


def test_convite_usado_duas_vezes_e_recusado(convites_enviados):
    _, dono = _dono()
    client.post("/convites", json={"email": "duas@exemplo.com", "papel": "cliente"}, headers=dono)
    token = convites_enviados[-1]["token"]
    assert (
        client.post(
            "/convites/aceitar", json={"token": token, "nome": "Ana", "senha": "senha123", "aceita_termos": True}
        ).status_code
        == 200
    )
    segunda = client.post(
        "/convites/aceitar", json={"token": token, "nome": "Bia", "senha": "senha123", "aceita_termos": True}
    )
    assert segunda.status_code == 400


def test_convite_expirado_e_recusado(convites_enviados):
    from app.models.convite import Convite

    _, dono = _dono()
    client.post("/convites", json={"email": "tarde@exemplo.com", "papel": "cliente"}, headers=dono)
    db = TestingSessionLocal()
    db.query(Convite).update({"expira_em": datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)})
    db.commit()
    db.close()

    resp = client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Ana", "senha": "senha123", "aceita_termos": True},
    )
    assert resp.status_code == 400
    assert _logar("tarde@exemplo.com").status_code == 401  # nada foi criado


def test_token_de_convite_inexistente_e_recusado():
    assert client.post("/convites/aceitar", json={"token": "x" * 43}).status_code == 400


def test_conta_nova_precisa_de_nome_e_senha_e_o_convite_continua_valido(convites_enviados):
    _, dono = _dono()
    client.post("/convites", json={"email": "sem-senha@exemplo.com", "papel": "cliente"}, headers=dono)
    token = convites_enviados[-1]["token"]
    assert client.post("/convites/aceitar", json={"token": token}).status_code == 422
    assert (
        client.post(
            "/convites/aceitar", json={"token": token, "nome": "Ana", "senha": "senha123", "aceita_termos": True}
        ).status_code
        == 200
    )


def test_quem_ja_faz_parte_nao_e_convidado_de_novo(convites_enviados):
    _, dono = _dono()
    client.post("/convites", json={"email": "membro@exemplo.com", "papel": "cliente"}, headers=dono)
    client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Ana", "senha": "senha123", "aceita_termos": True},
    )
    resp = client.post("/convites", json={"email": "membro@exemplo.com", "papel": "encarregado"}, headers=dono)
    assert resp.status_code == 409


# ── Equipe da empresa ativa (Fase 4a) ────────────────────────────────────────


def test_dono_lista_a_equipe_da_empresa_ativa_e_mais_ninguem_ve(convites_enviados):
    cad, dono = _dono("dono-eq@exemplo.com", "Rocha Reformas")
    client.post("/convites", json={"email": "enc-eq@exemplo.com", "papel": "encarregado"}, headers=dono)
    client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Zé", "senha": "senha123", "aceita_termos": True},
    )
    _dono("dono-outra@exemplo.com", "Outra Empresa")  # equipe de outra empresa não aparece

    resp = client.get("/equipe", headers=dono)
    assert resp.status_code == 200
    equipe = {(m["email"], m["papel"]) for m in resp.json()}
    assert equipe == {("dono-eq@exemplo.com", "dono"), ("enc-eq@exemplo.com", "encarregado")}

    encarregado = _auth(_logar("enc-eq@exemplo.com").json()["access_token"])
    assert client.get("/equipe", headers=encarregado).status_code == 403
    sem_tenant = _auth(_usuario_sem_vinculo("solto-eq@exemplo.com")["access_token"])
    assert client.get("/equipe", headers=sem_tenant).status_code == 403
    assert client.get("/equipe").status_code == 401


def test_equipe_segue_a_empresa_ativa_de_quem_tem_varios_vinculos(convites_enviados):
    """Dono na empresa A e encarregado na B: com A ativa vê só a equipe de A; com B ativa, 403."""
    cad_a, dono_a = _dono("multi-eq@exemplo.com", "Empresa A")
    _, dono_b = _dono("dono-b-eq@exemplo.com", "Empresa B")
    client.post("/convites", json={"email": "multi-eq@exemplo.com", "papel": "encarregado"}, headers=dono_b)
    aceite = client.post("/convites/aceitar", json={"token": convites_enviados[-1]["token"]})  # usuário existente
    assert aceite.status_code == 200
    empresa_b = aceite.json()["empresa_id"]

    troca_a = client.post("/empresa-ativa", json={"empresa_id": cad_a["empresa"]["id"]}, headers=dono_a)
    resp = client.get("/equipe", headers=_auth(troca_a.json()["access_token"]))
    assert resp.status_code == 200
    assert {(m["email"], m["papel"]) for m in resp.json()} == {("multi-eq@exemplo.com", "dono")}

    troca_b = client.post("/empresa-ativa", json={"empresa_id": empresa_b}, headers=dono_a)
    assert _claims(troca_b.json()["access_token"])["papel"] == "encarregado"
    assert client.get("/equipe", headers=_auth(troca_b.json()["access_token"])).status_code == 403


def test_equipe_confere_o_vinculo_no_banco_e_nao_mostra_vinculo_desativado(convites_enviados):
    from app.models.empresa import Vinculo

    _, dono = _dono("dono-desl@exemplo.com", "Rocha Reformas")
    client.post("/convites", json={"email": "saiu@exemplo.com", "papel": "encarregado"}, headers=dono)
    client.post(
        "/convites/aceitar",
        json={"token": convites_enviados[-1]["token"], "nome": "Zé", "senha": "senha123", "aceita_termos": True},
    )

    db = TestingSessionLocal()
    saiu = db.query(Usuario).filter_by(email="saiu@exemplo.com").one()
    db.query(Vinculo).filter_by(usuario_id=saiu.id).update({"ativo": False})
    db.commit()
    assert {m["email"] for m in client.get("/equipe", headers=dono).json()} == {"dono-desl@exemplo.com"}

    # O token ainda diz "dono", mas o vínculo foi desativado: o banco manda
    eu = db.query(Usuario).filter_by(email="dono-desl@exemplo.com").one()
    db.query(Vinculo).filter_by(usuario_id=eu.id).update({"ativo": False})
    db.commit()
    db.close()
    assert client.get("/equipe", headers=dono).status_code == 403


# ── E-mail de verdade no Mailpit (Fase 13, docs/adr/014) ──────────────────────
# Rodam só com MAILPIT_URL definido (CI e dev): o envio passa pelo adaptador SMTP real até o
# Mailpit, e a mensagem é conferida pela API dele. Nenhum teste manda e-mail para fora.

MAILPIT_URL = os.environ.get("MAILPIT_URL", "").rstrip("/")
precisa_do_mailpit = pytest.mark.skipif(not MAILPIT_URL, reason="MAILPIT_URL não definido")


@pytest.fixture
def mailpit(monkeypatch):
    import httpx

    from app.core import email as email_mod

    smtp = MAILPIT_URL.split("//", 1)[-1].split(":", 1)[0]
    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", smtp)
    monkeypatch.setattr(email_mod.settings, "SMTP_PORT", int(os.environ.get("MAILPIT_SMTP_PORT", "1025")))
    monkeypatch.setattr(email_mod.settings, "SMTP_USERNAME", "")
    monkeypatch.setattr(email_mod.settings, "SMTP_STARTTLS", False)
    monkeypatch.setattr(email_mod.settings, "EMAIL_FROM", "nao-responda@nivelo.test")
    monkeypatch.setattr(email_mod.settings, "CATALOGO_URL", "http://nivelo.test")
    monkeypatch.setattr(email_mod.settings, "APP_BASE_URL", "")
    api = httpx.Client(base_url=f"{MAILPIT_URL}/api/v1", timeout=5)
    api.delete("/messages").raise_for_status()

    def mensagem_para(endereco, assunto=None):
        lista = api.get("/messages").raise_for_status().json()["messages"]
        achadas = [
            m
            for m in lista
            if any(d["Address"] == endereco for d in m["To"]) and (assunto is None or m["Subject"] == assunto)
        ]
        assert len(achadas) == 1, f"esperava 1 e-mail para {endereco}, chegaram {len(achadas)}"
        return api.get(f"/message/{achadas[0]['ID']}").raise_for_status().json()

    yield mensagem_para
    api.close()


def _token_do_link(texto, caminho):
    import re

    achado = re.search(rf"http://nivelo\.test{caminho}\?token=([A-Za-z0-9_\-]+)", texto)
    assert achado, f"link {caminho} não encontrado no e-mail"
    return achado.group(1)


@pytest.mark.mailpit
@precisa_do_mailpit
def test_redefinicao_de_senha_chega_ao_mailpit_com_link_valido(mailpit):
    _cadastrar("reset-mailpit@exemplo.com")

    assert client.post("/forgot-password", json={"email": "reset-mailpit@exemplo.com"}).status_code == 200

    msg = mailpit("reset-mailpit@exemplo.com", "Redefinição de senha — Nivelo")
    assert msg["Subject"] == "Redefinição de senha — Nivelo"
    assert msg["From"]["Address"] == "nao-responda@nivelo.test"
    token = _token_do_link(msg["Text"], "/reset-password")
    assert token in msg["HTML"]
    assert client.get(f"/validate-reset-token/{token}").json()["valid"] is True
    resp = client.post("/reset-password", json={"token": token, "nova_senha": "senhaNova123"})
    assert resp.status_code == 200
    assert _logar("reset-mailpit@exemplo.com", "senhaNova123").status_code == 200


@pytest.mark.mailpit
@precisa_do_mailpit
def test_convite_chega_ao_mailpit_com_link_valido(mailpit):
    _, dono = _dono("dono-mailpit@exemplo.com", "Rocha Reformas")

    resp = client.post("/convites", json={"email": "ze-mailpit@exemplo.com", "papel": "encarregado"}, headers=dono)
    assert resp.status_code == 201

    msg = mailpit("ze-mailpit@exemplo.com")
    assert msg["Subject"] == "Convite de Rocha Reformas no Nivelo"
    token = _token_do_link(msg["Text"], "/convite")
    aceite = client.post(
        "/convites/aceitar", json={"token": token, "nome": "Zé Encarregado", "senha": "senha123", "aceita_termos": True}
    )
    assert aceite.status_code == 200
    assert _logar("ze-mailpit@exemplo.com").status_code == 200


# ── Fase 16: templates, falha de envio e consentimento de marketing ───────────


@pytest.mark.parametrize("template", ["redefinicao_de_senha", "convite", "pagamento_falhou", "boas_vindas"])
def test_templates_tem_html_e_texto_e_escapam_o_que_vem_do_usuario(template):
    from app.core import email as email_mod

    valores = {
        "nome": "<b>Zé</b>",
        "quem": "<b>Zé</b>",
        "empresa": "Rocha & Filhos",
        "como": "encarregado",
        "horas": 72,
        "minutos": 30,
        "link": "http://nivelo.test/x?token=abc",
    }
    texto, pagina = email_mod.renderizar(template, "Assunto <teste>", **valores)
    assert "http://nivelo.test/x?token=abc" in texto and "http://nivelo.test/x?token=abc" in pagina
    assert "<b>Zé</b>" not in pagina
    if template in ("convite", "pagamento_falhou", "boas_vindas"):
        assert "Rocha &amp; Filhos" in pagina
    assert "#2F6B4F" in pagina and "Assunto &lt;teste&gt;" in pagina  # layout da marca
    assert "$" not in texto and "$" not in pagina  # nenhuma variável sobrando


def test_reply_to_vai_no_cabecalho_quando_configurado(monkeypatch):
    from app.core import email as email_mod

    _SmtpGravado.conexoes = []
    monkeypatch.setattr(email_mod.smtplib, "SMTP", _SmtpGravado)
    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "mailpit")
    monkeypatch.setattr(email_mod.settings, "SMTP_USERNAME", "")
    monkeypatch.setattr(email_mod.settings, "SMTP_STARTTLS", False)
    monkeypatch.setattr(email_mod.settings, "EMAIL_REPLY_TO", "suporte@nivelo.test")

    assert email_mod.send_boas_vindas_email("ana@exemplo.com", "Ana", "Ana Reformas") is True
    _, _, bruto = _SmtpGravado.conexoes[0]["envios"][0]
    assert message_from_string(bruto)["Reply-To"] == "suporte@nivelo.test"


def test_falha_de_envio_vira_log_estruturado_e_evento_sem_o_email(monkeypatch, caplog):
    import json
    import logging

    from app.core import email as email_mod

    eventos = []
    monkeypatch.setattr(email_mod, "registrar_evento", lambda acao, **k: eventos.append((acao, k)))

    import smtplib

    class SmtpRecusa:
        def __init__(self, *a, **k):
            raise smtplib.SMTPDataError(554, "cota diária excedida")

    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(email_mod.smtplib, "SMTP", SmtpRecusa)

    with caplog.at_level(logging.ERROR, logger="auth-service.email"):
        enviado = email_mod.send_convite_email(
            "segredo@exemplo.com", "tok", "Rocha", "cliente", "Ana", empresa_id="0190f3a0-0000-7000-8000-00000000000a"
        )

    assert enviado is False
    [(acao, dados)] = eventos
    assert acao == "email.falhou" and dados["recurso"] == "email"
    assert json.loads(dados["detalhes"])["tipo"] == "convite"
    linha = json.loads(caplog.records[-1].getMessage())
    assert linha["evento"] == "email.falhou" and "SMTPDataError" in linha["motivo"]
    assert "segredo@exemplo.com" not in caplog.text and "segredo@exemplo.com" not in str(eventos)


def test_convite_com_smtp_fora_responde_201_e_avisa_que_o_email_nao_saiu(monkeypatch):
    from app.core import email as email_mod

    class SmtpFora:
        def __init__(self, *a, **k):
            raise ConnectionError("SMTP indisponível")

    monkeypatch.setattr(email_mod.settings, "SMTP_HOST", "smtp.exemplo.com")
    monkeypatch.setattr(email_mod.smtplib, "SMTP", SmtpFora)
    _, dono = _dono("dono-smtp-fora@exemplo.com")

    resp = client.post("/convites", json={"email": "ze-fora@exemplo.com", "papel": "cliente"}, headers=dono)
    assert resp.status_code == 201
    assert resp.json()["email_enviado"] is False


def test_convite_enviado_responde_email_enviado(convites_enviados):
    _, dono = _dono("dono-ok@exemplo.com")
    resp = client.post("/convites", json={"email": "ze-ok@exemplo.com", "papel": "cliente"}, headers=dono)
    assert resp.status_code == 201 and resp.json()["email_enviado"] is True


def test_cadastro_sem_opt_in_registra_a_recusa_com_a_versao_do_texto():
    from app.core.config import settings

    cad = _cadastrar("sem-marketing@exemplo.com").json()["usuario"]
    assert cad["aceita_marketing"] is False
    assert cad["consentimento_versao"] == settings.CONSENTIMENTO_VERSAO and cad["consentimento_em"]


def test_cadastro_com_opt_in_marca_o_aceite():
    cad = _cadastrar("com-marketing@exemplo.com", aceita_marketing=True).json()["usuario"]
    assert cad["aceita_marketing"] is True


def test_troca_de_consentimento_vale_so_para_a_propria_conta():
    _cadastrar("ana-consente@exemplo.com")
    _cadastrar("bia-consente@exemplo.com")
    ana = _auth(_logar("ana-consente@exemplo.com").json()["access_token"])
    bia = _auth(_logar("bia-consente@exemplo.com").json()["access_token"])

    assert client.put("/me/consentimento", json={"aceita_marketing": True}).status_code == 401
    resp = client.put("/me/consentimento", json={"aceita_marketing": True}, headers=ana)
    assert resp.status_code == 200 and resp.json()["aceita_marketing"] is True
    assert client.get("/me", headers=ana).json()["aceita_marketing"] is True
    assert client.get("/me", headers=bia).json()["aceita_marketing"] is False

    resp = client.put("/me/consentimento", json={"aceita_marketing": False}, headers=ana)
    assert resp.json()["aceita_marketing"] is False


@pytest.mark.mailpit
@precisa_do_mailpit
def test_boas_vindas_chega_ao_mailpit_depois_do_cadastro(mailpit):
    assert _cadastrar("boas-vindas@exemplo.com", "Ana Reformas").status_code == 201

    msg = mailpit("boas-vindas@exemplo.com", "Boas-vindas ao Nivelo")
    assert msg["Subject"] == "Boas-vindas ao Nivelo"
    assert "Ana Reformas" in msg["Text"] and "http://nivelo.test" in msg["Text"]


# ── Fase 17: refresh token rotativo (ADR 018) ─────────────────────────────────


def _sessao(email, empresa="Rocha Reformas"):
    """Cadastra e loga: devolve o corpo do login (access token e refresh)."""
    _cadastrar(email, empresa)
    corpo = _logar(email).json()
    assert corpo["refresh_token"]
    return corpo


def _refresh(token):
    return client.post("/refresh", json={"refresh_token": token})


def test_login_abre_uma_familia_e_o_banco_guarda_so_o_hash():
    from app.models.refresh_token import RefreshToken

    corpo = _sessao("sessao-hash@exemplo.com")
    db = TestingSessionLocal()
    [linha] = db.query(RefreshToken).all()
    assert linha.token_hash == hashlib.sha256(corpo["refresh_token"].encode()).hexdigest()
    assert corpo["refresh_token"] not in linha.token_hash
    assert linha.empresa_id is not None and linha.usado_em is None
    validade = linha.expira_em - datetime.now(UTC).replace(tzinfo=None)
    assert timedelta(days=29) < validade <= timedelta(days=30)
    db.close()


def test_access_token_vale_15_minutos():
    from jose import jwt

    corpo = _sessao("sessao-15min@exemplo.com")
    claims = jwt.get_unverified_claims(corpo["access_token"])
    duracao = datetime.fromtimestamp(claims["exp"], UTC) - datetime.now(UTC)
    assert timedelta(minutes=14) < duracao <= timedelta(minutes=15)


def test_refresh_gira_e_o_velho_deixa_de_valer():
    corpo = _sessao("sessao-gira@exemplo.com")
    primeiro = corpo["refresh_token"]

    resp = _refresh(primeiro)
    assert resp.status_code == 200
    segundo = resp.json()["refresh_token"]
    assert segundo and segundo != primeiro
    assert resp.json()["contexto"]["empresa_nome"] == "Rocha Reformas"
    assert _refresh(segundo).status_code == 200


def test_reuso_de_refresh_revoga_a_familia_e_emite_o_evento(monkeypatch):
    from app.core import sessoes

    eventos = []
    monkeypatch.setattr(sessoes, "registrar_evento", lambda acao, **k: eventos.append((acao, k)))
    corpo = _sessao("sessao-reuso@exemplo.com")
    primeiro = corpo["refresh_token"]
    segundo = _refresh(primeiro).json()["refresh_token"]

    assert _refresh(primeiro).status_code == 401  # reuso: alguém guardou o velho
    assert _refresh(segundo).status_code == 401  # a família inteira caiu
    assert [acao for acao, _ in eventos] == ["sessao.reuso_detectado"]
    assert eventos[0][1]["usuario_id"] == corpo["user"]["id"]


def test_refresh_desconhecido_expirado_e_revogado_sao_recusados():
    from app.models.refresh_token import RefreshToken

    assert _refresh("x" * 43).status_code == 401
    corpo = _sessao("sessao-expira@exemplo.com")
    db = TestingSessionLocal()
    linha = db.query(RefreshToken).one()
    linha.expira_em = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    db.close()
    assert _refresh(corpo["refresh_token"]).status_code == 401

    outro = _sessao("sessao-revogada@exemplo.com")
    assert (
        client.post("/logout", json={"refresh_token": outro["refresh_token"]}).json()["usuario_id"]
        == outro["user"]["id"]
    )
    assert _refresh(outro["refresh_token"]).status_code == 401


def test_logout_derruba_so_a_familia_daquele_login():
    _cadastrar("sessao-dois@exemplo.com")
    celular = _logar("sessao-dois@exemplo.com").json()["refresh_token"]
    notebook = _logar("sessao-dois@exemplo.com").json()["refresh_token"]

    client.post("/logout", json={"refresh_token": celular})
    assert _refresh(celular).status_code == 401
    assert _refresh(notebook).status_code == 200


def test_senha_nova_derruba_todas_as_sessoes(emails_enviados):
    _cadastrar("sessao-senha@exemplo.com")
    celular = _logar("sessao-senha@exemplo.com").json()["refresh_token"]
    notebook = _logar("sessao-senha@exemplo.com").json()["refresh_token"]

    client.post("/forgot-password", json={"email": "sessao-senha@exemplo.com"})
    token = emails_enviados[-1]["token"]
    assert client.post("/reset-password", json={"token": token, "nova_senha": "senhaNova123"}).status_code == 200

    assert _refresh(celular).status_code == 401
    assert _refresh(notebook).status_code == 401


def test_troca_de_empresa_gira_o_refresh_para_a_empresa_nova():
    corpo = _sessao("sessao-troca@exemplo.com", "Primeira Ltda")
    headers = _auth(corpo["access_token"])
    nova = client.post(
        "/empresas",
        json={"nome": "Segunda Ltda", "tipo_pessoa": "PF", "refresh_token": corpo["refresh_token"]},
        headers=headers,
    ).json()
    assert nova["contexto"]["empresa_nome"] == "Segunda Ltda" and nova["refresh_token"]
    # O refresh da empresa nova continua nela
    assert _refresh(nova["refresh_token"]).json()["contexto"]["empresa_nome"] == "Segunda Ltda"

    primeira = client.get("/vinculos", headers=_auth(nova["access_token"])).json()
    primeira_id = next(v["empresa_id"] for v in primeira if v["empresa_nome"] == "Primeira Ltda")
    depois = _logar("sessao-troca@exemplo.com").json()
    volta = client.post(
        "/empresa-ativa",
        json={"empresa_id": primeira_id, "refresh_token": depois["refresh_token"]},
        headers=_auth(depois["access_token"]),
    )
    assert volta.status_code == 200 and volta.json()["contexto"]["empresa_nome"] == "Primeira Ltda"
    assert _refresh(volta.json()["refresh_token"]).json()["contexto"]["empresa_nome"] == "Primeira Ltda"
    assert _refresh(depois["refresh_token"]).status_code == 401  # o velho foi usado na troca


def test_troca_de_empresa_com_refresh_de_outra_pessoa_e_recusada():
    ana = _sessao("sessao-ana@exemplo.com", "Ana Ltda")
    bia = _sessao("sessao-bia@exemplo.com", "Bia Ltda")
    resp = client.post(
        "/empresa-ativa",
        json={"empresa_id": ana["contexto"]["empresa_id"], "refresh_token": bia["refresh_token"]},
        headers=_auth(ana["access_token"]),
    )
    assert resp.status_code == 401
    assert _refresh(bia["refresh_token"]).status_code == 200  # o da Bia não foi tocado


def test_vinculo_desativado_derruba_o_refresh_daquela_empresa():
    from app.models.empresa import Vinculo

    corpo = _sessao("sessao-vinculo@exemplo.com")
    db = TestingSessionLocal()
    vinculo = db.query(Vinculo).filter_by(usuario_id=corpo["user"]["id"]).one()
    vinculo.ativo = False
    db.commit()
    db.close()

    assert _refresh(corpo["refresh_token"]).status_code == 401


# ── Aceite dos termos (Fase 19, ADR 019) ─────────────────────────────────────


def test_cadastro_sem_aceitar_os_termos_e_recusado_e_nada_e_criado():
    resp = _cadastrar("sem-termos@exemplo.com", aceita_termos=False)

    assert resp.status_code == 422
    assert "termos" in resp.json()["detail"]
    assert _logar("sem-termos@exemplo.com").status_code == 401


def test_cadastro_guarda_quando_e_qual_versao_dos_termos_foi_aceita():
    from app.core.config import settings

    _cadastrar("com-termos@exemplo.com")
    me = client.get("/me", headers=_auth(_logar("com-termos@exemplo.com").json()["access_token"])).json()

    assert me["termos_versao"] == settings.TERMOS_VERSAO and me["termos_aceitos_em"] is not None


def test_conta_nova_por_convite_precisa_aceitar_os_termos_e_o_convite_continua_valido(convites_enviados):
    from app.core.config import settings

    _, dono = _dono("dono-termos@exemplo.com")
    client.post("/convites", json={"email": "conv-termos@exemplo.com", "papel": "cliente"}, headers=dono)
    token = convites_enviados[-1]["token"]

    sem = client.post("/convites/aceitar", json={"token": token, "nome": "Ana", "senha": "senha123"})
    assert sem.status_code == 422 and "termos" in sem.json()["detail"]

    com = client.post(
        "/convites/aceitar", json={"token": token, "nome": "Ana", "senha": "senha123", "aceita_termos": True}
    )
    assert com.status_code == 200
    me = client.get("/me", headers=_auth(_logar("conv-termos@exemplo.com").json()["access_token"])).json()
    assert me["termos_versao"] == settings.TERMOS_VERSAO


def test_quem_ja_tem_conta_aceita_o_convite_sem_aceitar_os_termos_de_novo(convites_enviados):
    _cadastrar("ja-tem-conta@exemplo.com", empresa="Outra")
    _, dono = _dono("dono-termos-2@exemplo.com")
    client.post("/convites", json={"email": "ja-tem-conta@exemplo.com", "papel": "cliente"}, headers=dono)

    resp = client.post("/convites/aceitar", json={"token": convites_enviados[-1]["token"]})

    assert resp.status_code == 200 and resp.json()["novo_usuario"] is False


# ── LGPD: exclusão da conta e da empresa, avisos (Fase 19, ADR 019) ──────────


def _excluir_conta(headers, senha="senha123"):
    return client.request("DELETE", "/me", json={"senha": senha}, headers=headers)


def _vinculo(usuario_id, empresa_id, papel, ativo=True):
    from app.models.empresa import Vinculo

    db = TestingSessionLocal()
    db.add(Vinculo(usuario_id=usuario_id, empresa_id=uuid.UUID(empresa_id), papel=papel, ativo=ativo))
    db.commit()
    db.close()


def test_excluir_conta_com_senha_errada_responde_403_e_nada_sai():
    _, dono = _dono("conta-senha@exemplo.com")

    assert _excluir_conta(dono, senha="errada").status_code == 403
    assert _logar("conta-senha@exemplo.com").status_code == 200


def test_unica_dona_nao_exclui_a_conta_e_a_mensagem_diz_a_empresa():
    _, dono = _dono("unica@exemplo.com", empresa="Obras da Única")

    resp = _excluir_conta(dono)

    assert resp.status_code == 409 and "Obras da Única" in resp.json()["detail"]
    assert _logar("unica@exemplo.com").status_code == 200


def test_com_outro_dono_ativo_a_conta_sai_e_a_empresa_fica(interno):
    cad, dono = _dono("sai@exemplo.com", empresa="Dois Donos")
    empresa_id = cad["empresa"]["id"]
    outro_id, _ = _criar_e_logar("fica@exemplo.com")
    _vinculo(outro_id, empresa_id, "dono")

    assert _excluir_conta(dono).status_code == 204

    assert _logar("sai@exemplo.com").status_code == 401
    nomes = client.get(f"/internal/empresas/{empresa_id}/nomes", headers=interno).json()
    assert [p["nome"] for p in nomes["pessoas"]] == ["User Teste"]


def test_outro_dono_inativo_nao_conta_para_liberar_a_conta():
    cad, dono = _dono("inativo-dono@exemplo.com")
    _vinculo(_criar_e_logar("ex-dono@exemplo.com")[0], cad["empresa"]["id"], "dono", ativo=False)

    assert _excluir_conta(dono).status_code == 409


def test_quem_so_e_encarregado_exclui_a_conta_e_os_convites_que_criou_saem_junto(convites_enviados):
    from app.models.convite import Convite

    cad, dono = _dono("dono-convidador@exemplo.com")
    enc_id, enc = _criar_e_logar("enc-sai@exemplo.com", senha="senha123")
    _vinculo(enc_id, cad["empresa"]["id"], "encarregado")
    db = TestingSessionLocal()
    db.add(
        Convite(
            empresa_id=uuid.UUID(cad["empresa"]["id"]),
            email="x@exemplo.com",
            papel="cliente",
            token_hash="h" * 64,
            criado_por=enc_id,
            expira_em=datetime.now(UTC) + timedelta(days=1),
        )
    )
    db.commit()
    db.close()

    assert _excluir_conta(enc).status_code == 204

    db = TestingSessionLocal()
    assert db.query(Convite).filter(Convite.criado_por == enc_id).count() == 0
    db.close()
    assert _logar("enc-sai@exemplo.com", senha="senha123").status_code == 401


def test_excluir_conta_exige_login():
    assert client.request("DELETE", "/me", json={"senha": "x"}).status_code == 401


def test_excluir_empresa_pela_rota_interna_apaga_vinculos_e_convites_e_e_idempotente(interno, convites_enviados):
    from app.models.convite import Convite
    from app.models.empresa import Empresa, Vinculo

    cad, dono = _dono("apagar-empresa@exemplo.com", empresa="Vai Sumir")
    empresa_id = cad["empresa"]["id"]
    client.post("/convites", json={"email": "convidado@exemplo.com", "papel": "cliente"}, headers=dono)

    assert client.delete(f"/internal/empresas/{empresa_id}").status_code == 401
    assert client.delete(f"/internal/empresas/{empresa_id}", headers=interno).status_code == 204
    assert client.delete(f"/internal/empresas/{empresa_id}", headers=interno).status_code == 204

    db = TestingSessionLocal()
    alvo = uuid.UUID(empresa_id)
    assert db.get(Empresa, alvo) is None
    assert db.query(Vinculo).filter(Vinculo.empresa_id == alvo).count() == 0
    assert db.query(Convite).filter(Convite.empresa_id == alvo).count() == 0
    db.close()
    # A conta continua; sem empresa, o login entra sem contexto
    login = _logar("apagar-empresa@exemplo.com")
    assert login.status_code == 200 and login.json()["contexto"] is None


def test_aviso_de_exportacao_vai_so_para_quem_ainda_e_dono(monkeypatch, interno):
    from app.routes import internos

    enviados = []
    monkeypatch.setattr(
        internos,
        "send_exportacao_pronta_email",
        lambda email, nome, empresa, horas, **_: enviados.append(email) or True,
    )
    cad, _ = _dono("exporta@exemplo.com", empresa="Exporta Obras")
    empresa_id = cad["empresa"]["id"]
    enc_id, _ = _criar_e_logar("enc-exporta@exemplo.com")
    _vinculo(enc_id, empresa_id, "encarregado")
    url = "/internal/avisos/exportacao-pronta"

    assert client.post(url, json={"usuario_id": 1, "empresa_id": empresa_id, "horas": 24}).status_code == 401
    dono_id = cad["usuario"]["id"]
    ok = client.post(url, json={"usuario_id": dono_id, "empresa_id": empresa_id, "horas": 24}, headers=interno)
    nao = client.post(url, json={"usuario_id": enc_id, "empresa_id": empresa_id, "horas": 24}, headers=interno)

    assert ok.json() == {"enviados": 1} and nao.json() == {"enviados": 0}
    assert enviados == ["exporta@exemplo.com"]


def test_aviso_de_exclusao_agendada_vai_para_os_donos_com_a_data(monkeypatch, interno):
    from app.routes import internos

    enviados = []
    monkeypatch.setattr(
        internos,
        "send_exclusao_agendada_email",
        lambda email, empresa, data, **_: enviados.append((email, data)) or True,
    )
    cad, _ = _dono("agenda@exemplo.com")
    enc_id, _ = _criar_e_logar("enc-agenda@exemplo.com")
    _vinculo(enc_id, cad["empresa"]["id"], "encarregado")

    resp = client.post(
        "/internal/avisos/exclusao-agendada",
        json={"empresa_id": cad["empresa"]["id"], "agendada_para": "2027-01-03"},
        headers=interno,
    )

    assert resp.json() == {"enviados": 1} and enviados == [("agenda@exemplo.com", "03/01/2027")]


def test_templates_dos_avisos_da_lgpd_renderizam_sem_variavel_sobrando():
    from app.core.email import renderizar

    for template, valores in (
        ("exportacao_pronta", {"nome": "Ana", "empresa": "X", "horas": 24, "link": "https://n/assinatura"}),
        ("exclusao_agendada", {"empresa": "X", "data": "03/01/2027", "link": "https://n/assinatura"}),
    ):
        texto, pagina = renderizar(template, "Assunto", **valores)
        assert "$" not in texto and "$" not in pagina and "https://n/assinatura" in texto
