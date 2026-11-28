"""Eventos técnicos do auth-service para o log-service (auditoria).

Auditoria não pode derrubar funcionalidade: sem `LOG_SERVICE_URL`/`LOG_INTERNAL_TOKEN`, ou com o
log-service fora do ar, o evento vira só uma linha de log.
"""

import logging
from datetime import UTC, datetime

import httpx

from app.core.config import settings

logger = logging.getLogger("auth-service.eventos")


def registrar_evento(
    acao: str,
    recurso: str | None = None,
    detalhes: str | None = None,
    usuario_id: int | None = None,
    empresa_id: str | None = None,
) -> None:
    if not settings.LOG_SERVICE_URL or not settings.LOG_INTERNAL_TOKEN:
        return
    payload = {
        "acao": acao,
        "origem": "auth-service",
        "timestamp": datetime.now(UTC).isoformat(),
        "recurso": recurso,
        "detalhes": detalhes,
        "usuario_id": usuario_id,
        "empresa_id": empresa_id,
    }
    try:
        resposta = httpx.post(
            f"{settings.LOG_SERVICE_URL.rstrip('/')}/eventos",
            json={k: v for k, v in payload.items() if v is not None},
            headers={"X-Internal-Token": settings.LOG_INTERNAL_TOKEN},
            timeout=1.5,
        )
        if resposta.status_code >= 400:
            logger.warning("log-service recusou o evento %s (HTTP %s)", acao, resposta.status_code)
    except Exception:
        logger.warning("log-service indisponível; evento %s perdido", acao)
