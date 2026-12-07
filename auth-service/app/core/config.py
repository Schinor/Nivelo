from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    # 15 min, com refresh token rotativo (docs/adr/018)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    PORT: int = 8001

    # SMTP (docs/adr/014): Mailpit no dev e no CI, relay do Brevo em produção.
    # SMTP_HOST vazio = e-mail desligado. Usuário vazio = sem login; o Mailpit não usa STARTTLS.
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = True
    EMAIL_FROM: str = "nao-responda@nivelo.app"
    EMAIL_FROM_NAME: str = "Nivelo"
    # Para onde vão as respostas (o remetente é nao-responda@); vazio = sem Reply-To
    EMAIL_REPLY_TO: str = ""

    # log-service, para os eventos técnicos (ex.: email.falhou). Vazio = só log local.
    LOG_SERVICE_URL: str = ""
    LOG_INTERNAL_TOKEN: str = ""

    # URL base pública da aplicação para os links dos e-mails. APP_BASE_URL é o nome novo;
    # CATALOGO_URL continua aceito enquanto a stack antiga existir.
    APP_BASE_URL: str = ""
    CATALOGO_URL: str = "http://localhost:8000"

    # Convite para entrar numa empresa: validade e uso único (o banco guarda só o hash)
    CONVITE_VALIDADE_HORAS: int = 72

    # Expiração do token de redefinição de senha em minutos (30 minutos)
    RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # Limite de solicitações de redefinição por usuário dentro da janela (anti-abuso)
    RESET_REQUEST_LIMIT: int = 3
    RESET_REQUEST_WINDOW_MINUTES: int = 15

    # Versão do texto de consentimento de marketing mostrado no cadastro e na conta (LGPD).
    # Mude quando o texto mudar: cada aceite guarda a versão que a pessoa viu.
    CONSENTIMENTO_VERSAO: str = "2026-11-28"

    # Versão dos termos de uso e da política de privacidade (páginas /termos e /privacidade).
    # Mude quando o texto mudar: cada aceite guarda a versão que a pessoa viu (ADR 019).
    TERMOS_VERSAO: str = "2026-12-04"

    # Somente desenvolvimento: sem SMTP_HOST, registra o link no log em vez de falhar
    EMAIL_LOG_LINK_WITHOUT_SMTP: bool = False

    # Token compartilhado com a API para as rotas /internal (webhook do Stripe já validado).
    # Vazio = rotas internas desligadas (503).
    AUTH_INTERNAL_TOKEN: str = ""

    # Admin da plataforma criado no primeiro boot, nunca pelo cadastro público.
    # Se o e-mail já existir, só garante a marca de admin (a senha não é trocada).
    ADMIN_EMAIL: str = ""
    ADMIN_SENHA_INICIAL: str = ""

    model_config = SettingsConfigDict(env_file=(".env", "../.env", "../../.env"), extra="ignore")


settings = Settings()
