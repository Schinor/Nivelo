import os
import sys

# Garante que o diretório raiz do backend esteja no sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute
from prometheus_client import CollectorRegistry
from prometheus_fastapi_instrumentator import Instrumentator
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.models  # noqa: F401 — força o registro dos models no metadata
from app.admin.api.rotas import router as admin_router
from app.admin.infrastructure.prometheus import ColetorDeAssinaturas
from app.assinaturas.api.rotas import router as assinaturas_router
from app.assinaturas.api.rotas import webhook_router as stripe_webhook_router
from app.assinaturas.infrastructure.direitos import ConsultaDireitosSQL
from app.clients import log_client
from app.core.database import SessaoDoSistema, SessionLocal
from app.dependencies import auditar_acesso_negado
from app.obras.api.convites import router as convites_router
from app.obras.api.diarios import router as diarios_router
from app.obras.api.logo import router as logo_router
from app.obras.api.relatorio import router as relatorio_router
from app.obras.api.rotas import router as obras_router
from app.obras.infrastructure.uso_do_plano import UsoDoPlanoSQL
from app.privacidade.api.dependencias import gateway_ou_nada
from app.privacidade.api.rotas import router as privacidade_router
from app.privacidade.infrastructure.auth_service import AuthServiceDaPrivacidade, NomesDaEmpresa
from app.privacidade.infrastructure.bucket import BucketDaPrivacidade
from app.privacidade.infrastructure.tarefa import TarefaDaPrivacidade, rodar_tarefa
from app.routes.auth import router as auth_router
from app.routes.logs import router as logs_router
from app.routes.observability_proxy import router as observability_router
from app.routes.perfis import router as perfis_router
from app.routes.storage_proxy import router as storage_router
from app.shared.api.health import router as health_router
from app.shared.api.problem_details import registrar_handlers
from app.shared.api.request_id import RequestIdMiddleware
from app.shared.api.spa import registrar_spa
from app.shared.domain.erros import ErroDeDominio
from app.shared.infrastructure.log_service import PublicadorNoLogService
from app.shared.infrastructure.outbox import RelayDaOutbox, rodar_relay

# Loggers "nivelo.api.*" em INFO no stdout (ex.: event.id/tipo/usuario_id do webhook do Stripe).
# Sem isso só WARNING+ aparece, pelo handler de último recurso do Python.
_log_handler = logging.StreamHandler()
_log_handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
logging.getLogger("nivelo.api").addHandler(_log_handler)
logging.getLogger("nivelo.api").setLevel(logging.INFO)

# O esquema vem das migrações Alembic (alembic upgrade head roda antes do uvicorn; ver Dockerfile)


@asynccontextmanager
async def ciclo_de_vida(_app: FastAPI) -> AsyncIterator[None]:
    """Duas tasks asyncio no próprio processo da API, sem container novo:

    - relay da outbox (ADR 003 e 012): a cada 1 s publica no log-service os eventos gravados;
    - tarefa da LGPD (ADR 019): a cada minuto gera as exportações, apaga as vencidas e executa
      as exclusões de empresa que chegaram à data.
    """
    parar = asyncio.Event()
    # A outbox não tem tenant e só a role nivelo_api_sistema lê a tabela (ADR 016)
    relay = RelayDaOutbox(SessaoDoSistema, PublicadorNoLogService())
    privacidade = TarefaDaPrivacidade(
        SessaoDoSistema,
        SessionLocal,
        BucketDaPrivacidade(),
        AuthServiceDaPrivacidade(),
        NomesDaEmpresa(),
        gateway_ou_nada,
    )
    tarefas = [
        asyncio.create_task(rodar_relay(relay, parar), name="relay-da-outbox"),
        asyncio.create_task(rodar_tarefa(privacidade, parar), name="tarefa-da-lgpd"),
    ]
    try:
        yield
    finally:
        parar.set()
        await asyncio.gather(*tarefas)


def _operation_id(rota: APIRoute) -> str:
    """operationId = nome da função da rota (ex.: `registrar_diario`). O cliente do front é
    gerado do OpenAPI (ng-openapi-gen) e fica com nomes legíveis (`registrarDiario`)."""
    return rota.name


app = FastAPI(
    title="Nivelo API",
    generate_unique_id_function=_operation_id,
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=ciclo_de_vida,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
# Por último = mais externo: o Request ID já existe quando qualquer outro middleware ou handler roda
app.add_middleware(RequestIdMiddleware)

# Raiz de composição: Obras pede os direitos do plano pela porta `ConsultaDireitos` e não pode
# importar a infraestrutura de Assinaturas (import-linter). A implementação é ligada aqui.
app.state.consulta_direitos = ConsultaDireitosSQL
# O contrário vale para o uso do plano: Assinaturas pergunta a Obras pela porta `UsoDoPlano`
app.state.uso_do_plano = UsoDoPlanoSQL

# Rotas da API
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(obras_router)
app.include_router(assinaturas_router)
app.include_router(diarios_router)
app.include_router(convites_router)
app.include_router(relatorio_router)
app.include_router(logo_router)
app.include_router(privacidade_router)
app.include_router(logs_router)
app.include_router(admin_router)
app.include_router(perfis_router)
app.include_router(stripe_webhook_router)
# Precisam vir antes do fallback da SPA (abaixo) para /grafana, /prometheus e /storage não caírem no index.html.
app.include_router(observability_router)
app.include_router(storage_router)


async def auditar_403(request: Request, exc: StarletteHTTPException) -> None:
    """Ponto central da auditoria de negação: TODA resposta 403 gera 'acesso.negado'."""
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        await auditar_acesso_negado(request)


async def auditar_erro_de_dominio(request: Request, exc: ErroDeDominio) -> None:
    """- 403 de regra de negócio (ex.: encarregado revisando diário de outro): `acesso.negado`,
      como todo 403.
    - 404 de um recurso que existe em outra empresa: a resposta é a mesma de "não existe", e a
      auditoria registra `recurso.nao_encontrado_outro_tenant` (a rota anota quando é o caso)."""
    if exc.status == status.HTTP_403_FORBIDDEN:
        await auditar_acesso_negado(request)
        return
    anotado = getattr(request.state, "nao_encontrado_outro_tenant", None)
    if exc.status == status.HTTP_404_NOT_FOUND and anotado:
        await log_client.registrar(
            "recurso.nao_encontrado_outro_tenant",
            request,
            usuario_id=anotado["usuario_id"],
            recurso=anotado["recurso"],
            detalhes=f"{request.method} {request.url.path}",
            empresa_id=anotado["empresa_id"],
        )


registrar_handlers(app, antes_de_http=auditar_403, antes_de_dominio=auditar_erro_de_dominio)


# Registry próprio evita colisão de métricas quando mais de um app é importado no mesmo processo.
# Registrado antes do fallback da SPA para que /metrics não caia no index.html.
registro_de_metricas = CollectorRegistry()
registro_de_metricas.register(ColetorDeAssinaturas(SessionLocal))
Instrumentator(
    registry=registro_de_metricas,
    excluded_handlers=["/metrics", "/health", "/health/live", "/health/ready", "/health/deps"],
).instrument(app).expose(app, include_in_schema=False)

# Serve o frontend Angular (SPA fallback para suporte a HTML5 pushState routing)
STATIC_DIR = os.path.join(BASE_DIR, "static")
if not os.path.isdir(STATIC_DIR):
    STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

if os.path.isdir(STATIC_DIR):
    registrar_spa(app, STATIC_DIR)
