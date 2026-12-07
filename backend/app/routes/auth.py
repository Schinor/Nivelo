import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.assinaturas.application.assinatura_free import garantir_assinatura_free
from app.assinaturas.infrastructure.repositorio import RepositorioDeAssinaturasSQL
from app.clients import log_client
from app.clients.auth_client import forward_request
from app.core.api_responses import (
    AUTH_SERVICE_INDISPONIVEL,
    CREDENCIAIS_INVALIDAS,
    EMAIL_JA_CADASTRADO,
    NOT_FOUND_USER,
    RESET_TOKEN_INVALIDO,
    UNAUTHORIZED,
    forbidden,
    gestao_usuario_invalida,
)
from app.core.database import get_db
from app.dependencies import current_user, exigir_admin
from app.models.perfil import Perfil
from app.routes.sessao import (
    apagar_refresh,
    cabecalhos_do_cliente,
    exigir_origem_do_front,
    guardar_refresh,
    refresh_do_cookie,
)
from app.schemas.identidade import (
    CadastroIn,
    CadastroOut,
    EmpresaAtivaIn,
    EmpresaCriadaOut,
    EmpresaIn,
    MembroDaEquipeOut,
    TokenOut,
    VinculoOut,
)
from app.schemas.usuario import (
    ConsentimentoIn,
    ExclusaoDaContaIn,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    UsuarioOut,
    ValidateTokenResponse,
)
from app.services import storage
from app.shared.api import limite_de_taxa as limites
from app.shared.api.autenticacao import requer_papel
from app.shared.api.limite_de_taxa import MUITAS_TENTATIVAS
from app.shared.api.problem_details import problema
from app.shared.application.contexto import TenantContext
from app.shared.domain.ids import EmpresaId

logger = logging.getLogger("nivelo.api.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post(
    "/cadastro",
    response_model=CadastroOut,
    status_code=status.HTTP_201_CREATED,
    responses={**EMAIL_JA_CADASTRADO, **MUITAS_TENTATIVAS, **AUTH_SERVICE_INDISPONIVEL},
)
async def cadastro(payload: CadastroIn, request: Request, db: Session = Depends(get_db)):
    """Cria a empresa, o usuário e o vínculo `dono`. O papel nunca vem do corpo.

    A empresa nasce no plano Free: o módulo de assinaturas grava a própria tabela logo depois
    (o auth-service não escreve em tabela de outro contexto).
    """
    limites.CADASTRO_POR_IP.conferir_e_registrar(limites.ip_do_cliente(request))
    resposta = await forward_request("POST", "/cadastro", json_data=payload.model_dump(mode="json"))
    _assinatura_free(db, resposta.get("empresa", {}).get("id"))
    return resposta


def _assinatura_free(db: Session, empresa_id: str | None) -> None:
    """Falha aqui não desfaz o cadastro: a Fase 8 também cria a assinatura Free sob demanda."""
    if not empresa_id:
        return
    try:
        garantir_assinatura_free(RepositorioDeAssinaturasSQL(db), EmpresaId.de_texto(empresa_id))
    except Exception:
        logger.exception("não foi possível criar a assinatura Free da empresa %s", empresa_id)


def _repassar_token(request: Request) -> dict[str, str]:
    auth_header = request.headers.get("authorization")
    if not auth_header:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token não enviado", headers={"WWW-Authenticate": "Bearer"}
        )
    return {"authorization": auth_header}


@router.get("/vinculos", response_model=list[VinculoOut], responses={**UNAUTHORIZED, **AUTH_SERVICE_INDISPONIVEL})
async def listar_vinculos(request: Request):
    """Empresas do usuário e o papel em cada uma. Funciona com token sem tenant."""
    return await forward_request("GET", "/vinculos", headers=_repassar_token(request))


@router.get(
    "/equipe",
    response_model=list[MembroDaEquipeOut],
    responses={**UNAUTHORIZED, 403: {"description": "Só o dono"}, **AUTH_SERVICE_INDISPONIVEL},
)
async def listar_equipe(request: Request, _ctx: TenantContext = Depends(requer_papel("dono"))):
    """Quem tem vínculo ativo na empresa ativa (para escolher membros das obras). Só o dono."""
    return await forward_request("GET", "/equipe", headers=_repassar_token(request))


@router.post(
    "/empresas",
    response_model=EmpresaCriadaOut,
    status_code=status.HTTP_201_CREATED,
    responses={**UNAUTHORIZED, **AUTH_SERVICE_INDISPONIVEL},
)
async def criar_empresa(payload: EmpresaIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Nova empresa com o usuário logado como dono. Funciona com token sem tenant. Nasce no Free.
    O refresh do cookie gira junto, já com a empresa nova (ADR 018)."""
    _repassar_token(request)
    corpo = {**payload.model_dump(mode="json"), "refresh_token": refresh_do_cookie(request)}
    resposta = await forward_request(
        "POST", "/empresas", json_data=corpo, headers=cabecalhos_do_cliente(request, com_token=True)
    )
    _assinatura_free(db, resposta.get("empresa", {}).get("id"))
    return guardar_refresh(response, resposta)


@router.post("/empresa-ativa", response_model=TokenOut, responses={**UNAUTHORIZED, **AUTH_SERVICE_INDISPONIVEL})
async def trocar_empresa_ativa(payload: EmpresaAtivaIn, request: Request, response: Response):
    """Troca a empresa ativa: confere o vínculo e devolve um token novo. O refresh do cookie gira
    junto, então o próximo refresh continua na empresa nova (ADR 018)."""
    _repassar_token(request)
    corpo = {**payload.model_dump(mode="json"), "refresh_token": refresh_do_cookie(request)}
    resposta = await forward_request(
        "POST", "/empresa-ativa", json_data=corpo, headers=cabecalhos_do_cliente(request, com_token=True)
    )
    return guardar_refresh(response, resposta)


@router.post(
    "/login",
    response_model=TokenOut,
    responses={**CREDENCIAIS_INVALIDAS, **MUITAS_TENTATIVAS, **AUTH_SERVICE_INDISPONIVEL},
)
async def login(
    request: Request,
    response: Response,
    background: BackgroundTasks,
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """Devolve o access token (15 min) no corpo e põe o refresh no cookie HttpOnly (ADR 018).

    Acima do limite de falhas (por IP ou por e-mail), 429 antes de consultar a senha."""
    ip = limites.ip_do_cliente(request)
    email = form_data.username.strip().lower()
    limites.LOGIN_FALHAS_POR_IP.conferir(ip)
    limites.LOGIN_FALHAS_POR_EMAIL.conferir(email)
    try:
        resposta = await forward_request(
            "POST",
            "/login",
            data={"username": form_data.username, "password": form_data.password},
            headers=cabecalhos_do_cliente(request),
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            limites.LOGIN_FALHAS_POR_IP.registrar(ip)
            limites.LOGIN_FALHAS_POR_EMAIL.registrar(email)
            # Await direto: BackgroundTasks se perde quando a rota levanta exceção.
            # Sem o e-mail digitado: a auditoria guarda só ids (ADR 019)
            await log_client.registrar("login_falhou", request)
        raise

    limites.LOGIN_FALHAS_POR_EMAIL.esquecer(email)
    background.add_task(
        log_client.registrar,
        "login",
        request,
        usuario_id=(resposta.get("user") or {}).get("id"),
    )
    return guardar_refresh(response, resposta)


@router.post(
    "/refresh",
    response_model=TokenOut,
    responses={
        401: {"description": "Sem sessão, ou sessão expirada, revogada ou reusada"},
        403: {"description": "Origem não permitida"},
        **AUTH_SERVICE_INDISPONIVEL,
    },
)
async def refresh(request: Request, response: Response):
    """Troca o refresh do cookie por um novo e devolve um access token novo. Só de uma página
    do Nivelo (Origin). Recusado, o cookie é apagado."""
    exigir_origem_do_front(request)
    token = refresh_do_cookie(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sem sessão. Entre de novo.")
    try:
        resposta = await forward_request(
            "POST", "/refresh", json_data={"refresh_token": token}, headers=cabecalhos_do_cliente(request)
        )
    except HTTPException as erro:
        if erro.status_code == status.HTTP_401_UNAUTHORIZED:
            # O 401 vira resposta com o cookie apagado (o HTTPException descartaria o Set-Cookie)
            negada = problema(
                request, 401, "Sessão expirada. Entre de novo.", type_="https://nivelo/erros/sessao-expirada"
            )
            apagar_refresh(negada)
            return negada
        raise
    return guardar_refresh(response, resposta)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={**UNAUTHORIZED},
)
async def logout(
    request: Request,
    background: BackgroundTasks,
    user: dict = Depends(current_user),
):
    """Revoga a família do refresh do cookie (ADR 018), apaga o cookie e registra na auditoria.
    O access token em uso expira sozinho em até 15 min."""
    token = refresh_do_cookie(request)
    if token:
        try:
            await forward_request("POST", "/logout", json_data={"refresh_token": token})
        except HTTPException:
            logger.warning("logout: não foi possível revogar o refresh no auth-service")
    background.add_task(log_client.registrar, "logout", request, usuario_id=user["id"])
    resposta = Response(status_code=status.HTTP_204_NO_CONTENT)
    apagar_refresh(resposta)
    return resposta


@router.get("/me", response_model=UsuarioOut, responses={**UNAUTHORIZED, **AUTH_SERVICE_INDISPONIVEL})
async def me(request: Request):
    auth_header = request.headers.get("authorization")
    if not auth_header:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token não fornecido")
    return await forward_request(
        "GET",
        "/me",
        headers={"authorization": auth_header},
    )


@router.put("/me/consentimento", response_model=UsuarioOut, responses={**UNAUTHORIZED, **AUTH_SERVICE_INDISPONIVEL})
async def trocar_consentimento(payload: ConsentimentoIn, request: Request):
    """A própria pessoa aceita ou recusa os e-mails de marketing (LGPD). A conta é a do token."""
    auth_header = request.headers.get("authorization")
    if not auth_header:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token não fornecido")
    return await forward_request(
        "PUT", "/me/consentimento", json_data=payload.model_dump(), headers={"authorization": auth_header}
    )


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    responses={**MUITAS_TENTATIVAS, **AUTH_SERVICE_INDISPONIVEL},
)
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    limites.ESQUECI_A_SENHA_POR_IP.conferir_e_registrar(limites.ip_do_cliente(request))
    return await forward_request("POST", "/forgot-password", json_data=payload.model_dump())


@router.get(
    "/validate-reset-token/{token}",
    response_model=ValidateTokenResponse,
    responses={**AUTH_SERVICE_INDISPONIVEL},
)
async def validate_reset_token(token: str):
    return await forward_request("GET", f"/validate-reset-token/{token}")


@router.post(
    "/reset-password",
    response_model=ResetPasswordResponse,
    responses={**RESET_TOKEN_INVALIDO, **MUITAS_TENTATIVAS, **AUTH_SERVICE_INDISPONIVEL},
)
async def reset_password(payload: ResetPasswordRequest, request: Request):
    limites.REDEFINIR_SENHA_POR_IP.conferir_e_registrar(limites.ip_do_cliente(request))
    return await forward_request("POST", "/reset-password", json_data=payload.model_dump())


@router.get(
    "/users",
    response_model=list[UsuarioOut],
    responses={**UNAUTHORIZED, **forbidden("admin da plataforma"), **AUTH_SERVICE_INDISPONIVEL},
)
async def list_users(request: Request, _admin: dict = Depends(exigir_admin)):
    return await forward_request("GET", "/users", headers={"authorization": request.headers.get("authorization")})


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **UNAUTHORIZED,
        403: {"description": "Senha incorreta"},
        409: {"description": "A pessoa é a única dona ativa de alguma empresa; a mensagem diz quais"},
        **AUTH_SERVICE_INDISPONIVEL,
    },
)
async def excluir_minha_conta(
    payload: ExclusaoDaContaIn,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    usuario: dict = Depends(current_user),
) -> Response:
    """Exclui a própria conta, confirmando a senha (LGPD, ADR 019). O auth-service confere e
    apaga primeiro: se recusar (senha errada, única dona de uma empresa), nada sai daqui. Depois
    saem o perfil e a foto, e o cookie da sessão é apagado."""
    await forward_request(
        "DELETE",
        "/me",
        json_data=payload.model_dump(),
        headers={"authorization": request.headers.get("authorization")},
    )
    perfil = db.get(Perfil, usuario["id"])
    foto_key = perfil.foto_key if perfil else None
    if perfil:
        db.delete(perfil)
        db.commit()
    if foto_key:
        background.add_task(_apagar_foto_best_effort, foto_key)
    background.add_task(log_client.registrar, "conta_excluida", request, usuario_id=usuario["id"])
    resposta = Response(status_code=status.HTTP_204_NO_CONTENT, background=background)
    apagar_refresh(resposta)
    return resposta


def _apagar_foto_best_effort(chave: str) -> None:
    try:
        storage.apagar_objeto(chave)
    except Exception:
        logger.warning("não foi possível apagar a foto %s do usuário removido", chave)


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **gestao_usuario_invalida(),
        **UNAUTHORIZED,
        **forbidden("admin da plataforma"),
        **NOT_FOUND_USER,
        **AUTH_SERVICE_INDISPONIVEL,
    },
)
async def delete_user(
    user_id: int,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    admin: dict = Depends(exigir_admin),
):
    """Remove o perfil (com a foto) na API e, em seguida, a conta no auth-service.

    As recusas do auth-service (própria conta, usuário inexistente) são conferidas
    antes de apagar qualquer coisa.
    """
    if user_id == admin["id"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Você não pode alterar ou remover a sua própria conta por aqui",
        )
    # 404 se não existir; com o token do próprio admin, como o DELETE abaixo
    await forward_request(
        "GET",
        f"/users/{user_id}",
        headers={"authorization": request.headers.get("authorization")},
    )

    perfil = db.get(Perfil, user_id)
    foto_key = perfil.foto_key if perfil else None
    if perfil:
        db.delete(perfil)
    db.commit()

    await forward_request(
        "DELETE",
        f"/users/{user_id}",
        headers={"authorization": request.headers.get("authorization")},
    )

    if foto_key:
        background.add_task(_apagar_foto_best_effort, foto_key)

    background.add_task(
        log_client.registrar,
        "usuario_removido",
        request,
        usuario_id=admin["id"],
        recurso=f"usuario:{user_id}",
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/admin/status",
    responses={**UNAUTHORIZED, **forbidden("admin da plataforma"), **AUTH_SERVICE_INDISPONIVEL},
)
async def admin_status(request: Request, _admin: dict = Depends(exigir_admin)):
    return await forward_request(
        "GET", "/admin/status", headers={"authorization": request.headers.get("authorization")}
    )
