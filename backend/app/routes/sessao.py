"""Cookie do refresh token e conferência do Origin (ADR 018).

O refresh é opaco e só circula entre o navegador (cookie HttpOnly), a API e o auth-service. O
JavaScript da página nunca o lê: ele só existe no cookie e no corpo da chamada interna.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response, status

from app.core.config import settings

COOKIE_REFRESH = "nivelo_refresh"
CAMINHO_DO_COOKIE = "/api/auth"
CABECALHO_USER_AGENT = "x-cliente-user-agent"


def refresh_do_cookie(request: Request) -> str | None:
    return request.cookies.get(COOKIE_REFRESH) or None


def cabecalhos_do_cliente(request: Request, com_token: bool = False) -> dict[str, str]:
    """O que a API repassa ao auth-service: o user-agent do navegador e, se pedido, o JWT."""
    cabecalhos = {CABECALHO_USER_AGENT: request.headers.get("user-agent", "")[:255]}
    if com_token:
        cabecalhos["authorization"] = request.headers.get("authorization", "")
    return cabecalhos


def guardar_refresh(resposta_http: Response, corpo: dict[str, Any]) -> dict[str, Any]:
    """Tira o refresh do corpo do auth-service e o põe no cookie. Devolve o corpo sem ele."""
    refresh = corpo.pop("refresh_token", None)
    if refresh:
        resposta_http.set_cookie(
            COOKIE_REFRESH,
            refresh,
            max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
            path=CAMINHO_DO_COOKIE,
            httponly=True,
            secure=settings.COOKIE_SEGURO,
            samesite="strict",
        )
    return corpo


def apagar_refresh(resposta_http: Response) -> None:
    resposta_http.delete_cookie(
        COOKIE_REFRESH, path=CAMINHO_DO_COOKIE, httponly=True, secure=settings.COOKIE_SEGURO, samesite="strict"
    )


def _origem(url: str) -> str:
    partes = urlsplit(url.strip())
    return f"{partes.scheme}://{partes.netloc}".lower()


def exigir_origem_do_front(request: Request) -> None:
    """O refresh só é aceito de uma página do próprio Nivelo (além do SameSite=Strict)."""
    origem = request.headers.get("origin")
    if not origem or _origem(origem) != _origem(settings.FRONTEND_URL):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origem não permitida")
