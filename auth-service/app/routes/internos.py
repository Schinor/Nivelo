"""Rotas chamadas só pela API, pela rede interna, com o token compartilhado."""

import hmac
import logging
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.email import (
    send_aviso_de_inadimplencia_email,
    send_exclusao_agendada_email,
    send_exportacao_pronta_email,
)
from app.repositories import identidade_repo, usuario_repo

logger = logging.getLogger("auth-service.internos")


def exigir_token_interno(x_internal_token: str | None = Header(default=None)) -> None:
    if not settings.AUTH_INTERNAL_TOKEN:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Rotas internas desabilitadas")
    if not x_internal_token or not hmac.compare_digest(x_internal_token, settings.AUTH_INTERNAL_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token interno inválido")


router = APIRouter(prefix="/internal", tags=["interno"], dependencies=[Depends(exigir_token_interno)])


class AvisoDeInadimplenciaIn(BaseModel):
    empresa_id: uuid.UUID


class AvisoDeInadimplenciaOut(BaseModel):
    enviados: int


class EmpresaDaPlataformaOut(BaseModel):
    id: uuid.UUID
    nome: str
    usuario_ids: list[int]


class UsuarioDaPlataformaOut(BaseModel):
    id: int
    nome: str
    admin: bool


class ContasDaPlataformaOut(BaseModel):
    empresas: list[EmpresaDaPlataformaOut]
    usuarios: list[UsuarioDaPlataformaOut]


class PessoaDaEmpresaOut(BaseModel):
    id: int
    nome: str


class NomesDaEmpresaOut(BaseModel):
    nome: str
    pessoas: list[PessoaDaEmpresaOut]


@router.post("/avisos/inadimplencia", response_model=AvisoDeInadimplenciaOut)
def avisar_inadimplencia(payload: AvisoDeInadimplenciaIn, db: Session = Depends(get_db)):
    """Avisa os donos da empresa de que o pagamento da assinatura falhou."""
    enviados = 0
    for vinculo, usuario in identidade_repo.equipe(db, payload.empresa_id):
        if vinculo.papel != "dono":
            continue
        if send_aviso_de_inadimplencia_email(usuario.email, vinculo.empresa.nome, empresa_id=str(payload.empresa_id)):
            enviados += 1
    return AvisoDeInadimplenciaOut(enviados=enviados)


@router.get("/metricas/contas", response_model=ContasDaPlataformaOut)
def contas_da_plataforma(db: Session = Depends(get_db)):
    """Empresas com seus vínculos ativos e as contas, para o painel do admin. Sem e-mails."""
    empresas, usuarios = identidade_repo.contas_da_plataforma(db)
    return ContasDaPlataformaOut(
        empresas=[EmpresaDaPlataformaOut(id=e.id, nome=e.nome, usuario_ids=ids) for e, ids in empresas],
        usuarios=[UsuarioDaPlataformaOut(id=u.id, nome=u.nome, admin=u.admin) for u in usuarios],
    )


@router.get(
    "/empresas/{empresa_id}/nomes",
    response_model=NomesDaEmpresaOut,
    responses={404: {"description": "Empresa inexistente"}},
)
def nomes_da_empresa(empresa_id: uuid.UUID, db: Session = Depends(get_db)):
    """Nome da empresa e de quem já teve vínculo com ela, para o relatório em PDF. Sem e-mails.

    A API pede só a empresa ativa do token de quem gera o relatório (nunca um id vindo do corpo
    ou da URL dela)."""
    achado = identidade_repo.nomes_da_empresa(db, empresa_id)
    if achado is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Empresa não encontrada")
    empresa, usuarios = achado
    return NomesDaEmpresaOut(nome=empresa.nome, pessoas=[PessoaDaEmpresaOut(id=u.id, nome=u.nome) for u in usuarios])


# ── LGPD (ADR 019) ───────────────────────────────────────────────────────────


class AvisoDeExportacaoIn(BaseModel):
    usuario_id: int
    empresa_id: uuid.UUID
    horas: int


class AvisoDeExclusaoIn(BaseModel):
    empresa_id: uuid.UUID
    agendada_para: date


class AvisosEnviadosOut(BaseModel):
    enviados: int


@router.post("/avisos/exportacao-pronta", response_model=AvisosEnviadosOut)
def avisar_exportacao_pronta(payload: AvisoDeExportacaoIn, db: Session = Depends(get_db)):
    """Avisa quem pediu a exportação, se ainda é dono ativo da empresa (senão, ninguém)."""
    vinculo = identidade_repo.vinculo(db, payload.usuario_id, payload.empresa_id)
    usuario = usuario_repo.get_by_id(db, payload.usuario_id)
    if vinculo is None or not vinculo.ativo or vinculo.papel != "dono" or usuario is None:
        return AvisosEnviadosOut(enviados=0)
    enviado = send_exportacao_pronta_email(
        usuario.email,
        usuario.nome,
        vinculo.empresa.nome,
        payload.horas,
        usuario_id=usuario.id,
        empresa_id=str(payload.empresa_id),
    )
    return AvisosEnviadosOut(enviados=int(enviado))


@router.post("/avisos/exclusao-agendada", response_model=AvisosEnviadosOut)
def avisar_exclusao_agendada(payload: AvisoDeExclusaoIn, db: Session = Depends(get_db)):
    """Avisa todos os donos ativos: se não foi um deles, alguém pode desistir a tempo."""
    data = payload.agendada_para.strftime("%d/%m/%Y")
    enviados = 0
    for vinculo, usuario in identidade_repo.equipe(db, payload.empresa_id):
        if vinculo.papel != "dono":
            continue
        enviados += int(
            send_exclusao_agendada_email(
                usuario.email, vinculo.empresa.nome, data, usuario_id=usuario.id, empresa_id=str(payload.empresa_id)
            )
        )
    return AvisosEnviadosOut(enviados=enviados)


@router.delete("/empresas/{empresa_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_empresa(empresa_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    """Fim da exclusão agendada: a API já apagou os dados dela. Idempotente (204 se já não existe)."""
    if identidade_repo.excluir_empresa(db, empresa_id):
        db.commit()
        logger.info("empresa %s excluída (convites, vínculos e sessões)", empresa_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
