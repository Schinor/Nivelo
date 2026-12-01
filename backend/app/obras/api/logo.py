"""Logo da empresa que sai no relatório RDO.

Só o dono envia, troca, vê ou apaga (403 para os outros papéis). Enviar exige o plano
Construtora (402 nos outros, pela `PoliticaDePlano`); apagar vale em qualquer plano. A imagem é
regravada como PNG de até 600x200 e vai para o Garage; o banco guarda só a chave.
"""

from __future__ import annotations

import logging
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.assinaturas.domain.planos import PoliticaDePlano
from app.obras.api.dependencias import armazenamento_do_logo
from app.obras.infrastructure.armazenamento import ArmazenamentoNoGarage
from app.obras.infrastructure.imagens import ImagemInvalida, regravar_logo
from app.obras.infrastructure.logos import LogosDasEmpresasSQL
from app.shared.api.autenticacao import requer_papel
from app.shared.api.sessao import sessao_do_tenant
from app.shared.application.contexto import TenantContext
from app.shared.domain.ids import uuid7

logger = logging.getLogger("nivelo.api.logo")

router = APIRouter(prefix="/api", tags=["relatorio"])

R = dict[int | str, dict[str, Any]]
SEM_TENANT_OU_PAPEL: R = {
    401: {"description": "Sem token ou token inválido"},
    403: {"description": "Token sem empresa ativa, ou papel diferente de dono"},
}

LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_CHUNK_BYTES = 64 * 1024
LOGO_VALIDADE_DA_LEITURA_S = 600


class LogoOut(BaseModel):
    url: str
    expira_em_segundos: int


def _logo_out(armazenamento: ArmazenamentoNoGarage, chave: str) -> LogoOut:
    return LogoOut(
        url=armazenamento.url_para_ler(chave, LOGO_VALIDADE_DA_LEITURA_S),
        expira_em_segundos=LOGO_VALIDADE_DA_LEITURA_S,
    )


async def _ler_com_limite(arquivo: UploadFile) -> bytes:
    """Lê em pedaços e para assim que passar do limite, sem ler o resto."""
    buffer = bytearray()
    while pedaco := await arquivo.read(LOGO_CHUNK_BYTES):
        buffer.extend(pedaco)
        if len(buffer) > LOGO_MAX_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Logo maior que o limite de 2 MB")
    if not buffer:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Arquivo vazio")
    return bytes(buffer)


def _apagar_sem_falhar(armazenamento: ArmazenamentoNoGarage, chave: str) -> None:
    try:
        armazenamento.apagar(chave)
    except Exception:
        logger.warning("não foi possível apagar o logo antigo %s do storage", chave)


@router.get(
    "/empresa/logo",
    response_model=LogoOut,
    responses={**SEM_TENANT_OU_PAPEL, 404: {"description": "A empresa não enviou um logo"}},
)
def ver_logo(
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    armazenamento: ArmazenamentoNoGarage = Depends(armazenamento_do_logo),
) -> LogoOut:
    """O logo da empresa ativa, por URL de leitura válida por 10 min."""
    chave = LogosDasEmpresasSQL(db).chave_do_logo(ctx)
    if chave is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A empresa ainda não enviou um logo")
    return _logo_out(armazenamento, chave)


@router.put(
    "/empresa/logo",
    response_model=LogoOut,
    responses={
        **SEM_TENANT_OU_PAPEL,
        400: {"description": "Arquivo vazio"},
        402: {"description": "O logo no relatório é do plano Construtora (Problem Details com o plano sugerido)"},
        413: {"description": "Arquivo maior que 2 MB"},
        415: {"description": "Não é JPEG, PNG ou WEBP (conferido pelos bytes)"},
        502: {"description": "Object storage indisponível (o banco não muda)"},
    },
)
async def enviar_logo(
    request: Request,
    tarefas: BackgroundTasks,
    arquivo: UploadFile = File(description="JPEG, PNG ou WEBP de até 2 MB; vira PNG de até 600x200"),
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    armazenamento: ArmazenamentoNoGarage = Depends(armazenamento_do_logo),
) -> LogoOut:
    """Envia ou troca o logo da empresa que sai no relatório (só o plano Construtora)."""
    PoliticaDePlano.exigir_logo_no_relatorio(request.app.state.consulta_direitos(db).obter(ctx.empresa_id))
    dados = await _ler_com_limite(arquivo)
    try:
        png = await run_in_threadpool(regravar_logo, dados)
    except ImagemInvalida:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Envie uma imagem JPEG, PNG ou WEBP") from None
    chave = f"empresas/{ctx.empresa_id}/logo/{uuid7()}.png"
    try:
        await run_in_threadpool(armazenamento.enviar, chave, png, "image/png")
    except (BotoCoreError, ClientError):
        logger.warning("não foi possível gravar o logo no storage", exc_info=True)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Storage indisponível") from None
    anterior = LogosDasEmpresasSQL(db).guardar(ctx, chave, len(png))
    db.commit()
    if anterior:
        tarefas.add_task(_apagar_sem_falhar, armazenamento, anterior)
    return _logo_out(armazenamento, chave)


@router.delete(
    "/empresa/logo",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses=SEM_TENANT_OU_PAPEL,
)
def apagar_logo(
    tarefas: BackgroundTasks,
    ctx: TenantContext = Depends(requer_papel("dono")),
    db: Session = Depends(sessao_do_tenant),
    armazenamento: ArmazenamentoNoGarage = Depends(armazenamento_do_logo),
) -> Response:
    """Tira o logo da empresa (vale em qualquer plano)."""
    anterior = LogosDasEmpresasSQL(db).remover(ctx)
    db.commit()
    if anterior:
        tarefas.add_task(_apagar_sem_falhar, armazenamento, anterior)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
