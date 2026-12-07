from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Role nivelo_api: as requisições, sujeitas à RLS (ADR 016)
    DATABASE_URL: str
    # Role nivelo_api_sistema (BYPASSRLS): só as sessões sem tenant (painel admin, webhook do
    # Stripe, relay da outbox, auditoria do 404). Vazio = o mesmo banco do DATABASE_URL (SQLite).
    DATABASE_URL_SISTEMA: str = ""
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    # 15 min, com refresh token rotativo no cookie (ADR 018)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    # Cookie do refresh com Secure. Só os testes desligam (o TestClient fala HTTP)
    COOKIE_SEGURO: bool = True
    PORT: int = 8000
    AUTH_SERVICE_URL: str = "http://auth-service:8001"
    LOG_SERVICE_URL: str = "http://log-service:8002"
    LOG_INTERNAL_TOKEN: str = ""
    GRAFANA_INTERNAL_URL: str = "http://grafana:3000"
    PROMETHEUS_INTERNAL_URL: str = "http://prometheus:9090"
    PROMETHEUS_PROXY_PASSWORD: str = ""
    # Object storage (Garage, API S3) — foto de perfil
    STORAGE_ENDPOINT: str = "http://garage:3900"
    STORAGE_REGION: str = "garage"
    STORAGE_BUCKET: str = "catalogo-avatares"
    STORAGE_ACCESS_KEY: str = ""
    STORAGE_SECRET_KEY: str = ""
    STORAGE_BANDA_MINIMA_KBPS: int = 256
    STORAGE_MARGEM_USO_SEGUNDOS: int = 600
    STORAGE_EXPIRACAO_MAX_SEGUNDOS: int = 3600
    PERFIL_FOTO_MAX_BYTES: int = 2 * 1024 * 1024
    # Assinaturas no Stripe. Sem as chaves, checkout e webhook respondem 503 e o resto da API segue
    # funcionando (CI e dev não têm Stripe). O modo é escolhido de propósito: STRIPE_MODO_LIVE=true
    # aceita só a chave de produção; sem ele, só a de teste (Fase 19, docs/STRIPE.md).
    STRIPE_MODO_LIVE: bool = False
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_PRICE_PRO: str = ""
    STRIPE_PRICE_CONSTRUTORA: str = ""
    # Para onde o Stripe devolve o usuário depois do checkout (a SPA é servida pela própria API)
    FRONTEND_URL: str = "http://localhost:8000"
    # Token compartilhado com o auth-service para as rotas internas
    AUTH_INTERNAL_TOKEN: str = ""

    @model_validator(mode="after")
    def chave_do_modo_escolhido(self) -> "Settings":
        # Falha cedo nos dois sentidos: chave live sem querer cobraria cartões de verdade, e chave
        # de teste na produção live deixaria todo checkout de mentira. O formato é
        # <tipo>_<modo>_<resto> (secreta ou restrita); os prefixos não ficam escritos por extenso
        # para a busca por segredos do repositório não confundir a trava com uma chave.
        tipo, _, resto = self.STRIPE_SECRET_KEY.partition("_")
        if tipo not in {"sk", "rk"}:
            return self
        live = resto.startswith("live_")
        if live and not self.STRIPE_MODO_LIVE:
            raise ValueError(
                "STRIPE_SECRET_KEY é de produção; ligue STRIPE_MODO_LIVE=true para cobrar de verdade"
                " (sem isso, esta aplicação só aceita a chave de teste do Stripe)"
            )
        if not live and self.STRIPE_MODO_LIVE:
            raise ValueError("STRIPE_MODO_LIVE=true exige a chave de produção do Stripe, não a de teste")
        return self

    @property
    def stripe_configurado(self) -> bool:
        return bool(
            self.STRIPE_SECRET_KEY
            and self.STRIPE_WEBHOOK_SECRET
            and self.STRIPE_PRICE_PRO
            and self.STRIPE_PRICE_CONSTRUTORA
        )

    model_config = SettingsConfigDict(env_file=(".env", "../.env", "../../.env"), extra="ignore")


settings = Settings()
