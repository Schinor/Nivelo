"""Chamadas internas ao auth-service (token compartilhado, rede interna): os avisos por e-mail
e a parte da exclusão que mora no schema `auth`."""

from __future__ import annotations

import logging
from datetime import date

import httpx

from app.core.config import settings
from app.obras.infrastructure.nomes import NomesViaAuthService
from app.shared.application.contexto import TenantContext
from app.shared.application.erros import DependenciaIndisponivel
from app.shared.domain.ids import EmpresaId

logger = logging.getLogger("nivelo.api.privacidade")


def _url(caminho: str) -> str:
    return f"{settings.AUTH_SERVICE_URL.rstrip('/')}/internal{caminho}"


def _cabecalhos() -> dict[str, str]:
    return {"X-Internal-Token": settings.AUTH_INTERNAL_TOKEN}


class AuthServiceDaPrivacidade:
    def exclusao_agendada(self, empresa_id: EmpresaId, dia: date) -> None:
        try:
            httpx.post(
                _url("/avisos/exclusao-agendada"),
                json={"empresa_id": str(empresa_id), "agendada_para": dia.isoformat()},
                headers=_cabecalhos(),
                timeout=5.0,
            ).raise_for_status()
        except httpx.HTTPError:
            logger.warning("aviso da exclusão agendada de %s não saiu", empresa_id, exc_info=True)

    def exportacao_pronta(self, usuario_id: int, empresa_id: EmpresaId, horas: int) -> None:
        try:
            httpx.post(
                _url("/avisos/exportacao-pronta"),
                json={"usuario_id": usuario_id, "empresa_id": str(empresa_id), "horas": horas},
                headers=_cabecalhos(),
                timeout=5.0,
            ).raise_for_status()
        except httpx.HTTPError:
            logger.warning("aviso da exportação pronta de %s não saiu", empresa_id, exc_info=True)

    def excluir_empresa(self, empresa_id: EmpresaId) -> None:
        """Sem isso a exclusão não termina: a falha levanta e a tarefa tenta de novo depois."""
        try:
            httpx.delete(_url(f"/empresas/{empresa_id}"), headers=_cabecalhos(), timeout=10.0).raise_for_status()
        except httpx.HTTPError as erro:
            raise DependenciaIndisponivel(f"auth-service não apagou a empresa {empresa_id}: {erro}") from erro


class NomesDaEmpresa:
    """O nome da empresa (para confirmar a exclusão) e de quem aparece nos dados (exportação)."""

    def __init__(self) -> None:
        self._auth = NomesViaAuthService()

    def da_empresa_ativa(self, ctx: TenantContext) -> str:
        return self._auth.da_empresa_ativa(ctx).empresa

    def de(self, empresa_id: EmpresaId, usuario_id: int) -> dict[int, str]:
        """Melhor esforço: sem o auth-service, a exportação sai sem o `pessoas.json` preenchido."""
        try:
            return self._auth.da_empresa_ativa(TenantContext(empresa_id, usuario_id, "dono")).pessoas
        except DependenciaIndisponivel:
            return {}
