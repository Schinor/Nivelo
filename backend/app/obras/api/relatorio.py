"""Relatório RDO em PDF.

- `GET /api/obras/{id}/relatorio?de=&ate=`: o dono, e o encarregado e o cliente nas obras em que
  são membros. Obra de outra empresa ou sem acesso responde 404 (auditado quando é de outra
  empresa). Só diários publicados entram, para todos os papéis. Período de até 31 dias (422).
- O logo da empresa (`logo.py`) sai só enquanto a empresa estiver no Construtora; o rodapé
  "feito com Nivelo" sai nos outros planos.
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata
import uuid
from datetime import date
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Request,
    Response,
)
from sqlalchemy.orm import Session

from app.obras.api.dependencias import (
    auditando_404,
    nomes_da_empresa,
    relogio,
    renderizador_de_relatorio,
)
from app.obras.application.relatorio import ConsultaDeNomes, RenderizadorDeRelatorio, emitir_relatorio
from app.obras.domain.ids import ObraId
from app.obras.domain.relatorio import PeriodoDoRelatorio
from app.obras.infrastructure.consultas_do_relatorio import ConsultaDoRelatorioSQL
from app.obras.infrastructure.logos import LogosDasEmpresasSQL
from app.obras.infrastructure.modelos import ObraModel
from app.shared.api.autenticacao import tenant
from app.shared.api.request_id import obter_request_id
from app.shared.api.sessao import sessao_do_tenant
from app.shared.application.contexto import TenantContext
from app.shared.domain.relogio import Relogio
from app.shared.infrastructure.outbox import MetadadosDaRequisicao, gravar_na_outbox

logger = logging.getLogger("nivelo.api.relatorio")

router = APIRouter(prefix="/api", tags=["relatorio"])

R = dict[int | str, dict[str, Any]]
SEM_TENANT_OU_PAPEL: R = {
    401: {"description": "Sem token ou token inválido"},
    403: {"description": "Token sem empresa ativa, ou papel sem permissão para a ação"},
}

# A renderização pesa na memória (fotos reduzidas e o layout do WeasyPrint): no máximo duas ao
# mesmo tempo por processo; as outras esperam a vez, em vez de estourar o limite do container.
GERACOES_SIMULTANEAS = 2
_geracoes = threading.BoundedSemaphore(GERACOES_SIMULTANEAS)


def _nome_do_arquivo(obra: str, periodo: PeriodoDoRelatorio) -> str:
    sem_acento = unicodedata.normalize("NFKD", obra).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", sem_acento.lower()).strip("-")[:60] or "obra"
    return f"rdo-{slug}-{periodo.de.isoformat()}-a-{periodo.ate.isoformat()}.pdf"


@router.get(
    "/obras/{obra_id}/relatorio",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "O PDF do relatório"},
        **SEM_TENANT_OU_PAPEL,
        404: {"description": "Obra inexistente, removida, de outra empresa ou sem acesso"},
        422: {"description": "Período inválido: data final antes da inicial ou mais de 31 dias"},
        503: {"description": "O auth-service não respondeu (nomes da empresa e da equipe)"},
    },
)
def gerar_relatorio(
    obra_id: uuid.UUID,
    request: Request,
    de: date = Query(description="Primeiro dia do período (AAAA-MM-DD)"),
    ate: date = Query(description="Último dia do período, incluído (AAAA-MM-DD); até 31 dias depois de `de`"),
    ctx: TenantContext = Depends(tenant),
    db: Session = Depends(sessao_do_tenant),
    nomes: ConsultaDeNomes = Depends(nomes_da_empresa),
    renderizador: RenderizadorDeRelatorio = Depends(renderizador_de_relatorio),
    agora: Relogio = Depends(relogio),
) -> Response:
    """O RDO da obra no período, em PDF. Emite `relatorio.emitido` na auditoria."""
    periodo = PeriodoDoRelatorio(de, ate)
    with auditando_404(request, db, ctx, {ObraModel: obra_id}), _geracoes:
        gerado = emitir_relatorio(
            ctx,
            ObraId(obra_id),
            periodo,
            consulta=ConsultaDoRelatorioSQL(db),
            nomes=nomes,
            direitos=request.app.state.consulta_direitos(db),
            logos=LogosDasEmpresasSQL(db),
            renderizador=renderizador,
            relogio=agora,
        )
    gravar_na_outbox(db, [gerado.evento], MetadadosDaRequisicao(ator_papel=ctx.papel, request_id=obter_request_id()))
    db.commit()
    arquivo = _nome_do_arquivo(gerado.obra.nome, periodo)
    return Response(
        content=gerado.pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{arquivo}"', "Cache-Control": "no-store"},
    )
