"""Adaptador da porta `ConsultaDeNomes`: pede ao auth-service, pela rota interna, o nome da
empresa ativa e de quem já passou pela equipe. O id vem do token de quem gera o relatório."""

from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.obras.application.relatorio import NomesDaEmpresa
from app.shared.api.request_id import HEADER as REQUEST_ID_HEADER
from app.shared.api.request_id import obter_request_id
from app.shared.application.contexto import TenantContext
from app.shared.application.erros import DependenciaIndisponivel

logger = logging.getLogger("nivelo.api.relatorio")


class NomesViaAuthService:
    def da_empresa_ativa(self, ctx: TenantContext) -> NomesDaEmpresa:
        headers = {"X-Internal-Token": settings.AUTH_INTERNAL_TOKEN}
        request_id = obter_request_id()
        if request_id:
            headers[REQUEST_ID_HEADER] = request_id
        url = f"{settings.AUTH_SERVICE_URL.rstrip('/')}/internal/empresas/{ctx.empresa_id}/nomes"
        try:
            resp = httpx.get(url, headers=headers, timeout=5.0)
            resp.raise_for_status()
            corpo = resp.json()
            return NomesDaEmpresa(
                empresa=str(corpo["nome"]), pessoas={int(p["id"]): str(p["nome"]) for p in corpo["pessoas"]}
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning(
                "auth-service não respondeu aos nomes do relatório: confira AUTH_INTERNAL_TOKEN", exc_info=True
            )
            raise DependenciaIndisponivel("Não foi possível montar o relatório agora. Tente de novo.") from None
