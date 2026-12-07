import logging
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import sessoes
from app.core.api_responses import (
    CREDENCIAIS_INVALIDAS,
    RESET_TOKEN_INVALIDO,
    UNAUTHORIZED,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.email import send_boas_vindas_email, send_password_reset_email
from app.core.eventos import registrar_evento
from app.core.security import get_current_user, hash_password, verify_password
from app.models.usuario import Usuario
from app.repositories import identidade_repo, reset_token_repo, usuario_repo
from app.routes.identidade import CABECALHO_USER_AGENT, DOCUMENTO_EM_USO, resposta_de_token
from app.schemas.auth import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    ValidateTokenResponse,
)
from app.schemas.identidade import CadastroIn, CadastroOut, LogoutOut, RefreshIn, TokenOut
from app.schemas.usuario import ConsentimentoIn, ExclusaoDaContaIn, UsuarioOut

logger = logging.getLogger("auth-service.auth")

router = APIRouter(tags=["auth"])

FORGOT_PASSWORD_MESSAGE = (
    "Se o e-mail informado estiver cadastrado, enviaremos um link para redefinir a senha. "
    "Verifique sua caixa de entrada e o spam."
)


TERMOS_NAO_ACEITOS = "Para criar a conta, aceite os termos de uso e a política de privacidade."

EMAIL_EM_USO = 'Este e-mail já tem conta. Entre com ele e crie a nova empresa em "Nova empresa" (POST /auth/empresas).'


@router.post(
    "/cadastro",
    response_model=CadastroOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "E-mail ou CPF/CNPJ já cadastrado"},
        422: {"description": "Termos de uso e política de privacidade não aceitos"},
    },
)
def cadastro(payload: CadastroIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Cria a empresa, o usuário e o vínculo `dono` numa transação só.

    O papel nunca vem do corpo: quem se cadastra é sempre o dono da empresa que está criando.
    A decisão sobre e-mails de marketing (opt-in) fica registrada com a data e a versão do texto.
    O e-mail de boas-vindas sai depois da resposta; se falhar, vira só o evento email.falhou.
    """
    if not payload.aceita_termos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, TERMOS_NAO_ACEITOS)
    if usuario_repo.get_by_email(db, payload.email):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=EMAIL_EM_USO)
    if payload.documento and identidade_repo.documento_em_uso(db, payload.documento):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DOCUMENTO_EM_USO)

    usuario = Usuario(
        nome=payload.nome,
        email=payload.email.strip().lower(),
        senha_hash=hash_password(payload.senha),
    )
    usuario.decidir_marketing(payload.aceita_marketing, settings.CONSENTIMENTO_VERSAO)
    usuario.aceitar_termos(settings.TERMOS_VERSAO)
    try:
        db.add(usuario)
        db.flush()
        vinculo = identidade_repo.criar_empresa_com_dono(
            db, usuario.id, payload.empresa_nome, payload.tipo_pessoa, payload.documento
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="E-mail ou CPF/CNPJ já cadastrado")
    db.refresh(usuario)
    background.add_task(
        send_boas_vindas_email,
        usuario.email,
        usuario.nome,
        vinculo.empresa.nome,
        usuario_id=usuario.id,
        empresa_id=str(vinculo.empresa.id),
    )
    return {"usuario": usuario, "empresa": vinculo.empresa, "papel": vinculo.papel}


@router.post("/login", response_model=TokenOut, responses={**CREDENCIAIS_INVALIDAS})
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    user_agent: str | None = Header(default=None, alias=CABECALHO_USER_AGENT),
):
    """Escolhe o vínculo ativo mais recente. Sem vínculo, o token sai sem tenant. Abre uma
    família de refresh tokens (ADR 018)."""
    usuario = usuario_repo.get_by_email(db, form_data.username)
    if not usuario or not verify_password(form_data.password, usuario.senha_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha incorretos",
        )
    vinculo = None if usuario.admin_plataforma else identidade_repo.vinculo_para_login(db, usuario.id)
    return resposta_de_token(usuario, vinculo, sessoes.emitir(db, usuario, vinculo, user_agent))


SESSAO_EXPIRADA = "Sessão expirada. Entre de novo."


@router.post("/refresh", response_model=TokenOut, responses={401: {"description": SESSAO_EXPIRADA}})
def refresh(
    payload: RefreshIn,
    db: Session = Depends(get_db),
    user_agent: str | None = Header(default=None, alias=CABECALHO_USER_AGENT),
):
    """Troca o refresh por um novo (rotação) e devolve um access token novo. Reusar um refresh já
    trocado revoga a família inteira; vínculo desativado também derruba a sessão."""
    try:
        girada = sessoes.girar(db, payload.refresh_token, user_agent)
    except sessoes.RefreshInvalido:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSAO_EXPIRADA) from None
    return resposta_de_token(girada.usuario, girada.vinculo, girada.refresh_token)


@router.post("/logout", response_model=LogoutOut)
def logout(payload: RefreshIn, db: Session = Depends(get_db)):
    """Revoga a família do refresh: as rotações seguintes deste login deixam de valer."""
    return LogoutOut(usuario_id=sessoes.revogar_familia(db, payload.refresh_token))


@router.get("/me", response_model=UsuarioOut, responses={**UNAUTHORIZED})
def me(current_user=Depends(get_current_user)):
    return current_user


@router.put("/me/consentimento", response_model=UsuarioOut, responses={**UNAUTHORIZED})
def trocar_consentimento(
    payload: ConsentimentoIn, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)
):
    """A própria pessoa aceita ou recusa os e-mails de marketing. Só vale para a conta do token."""
    current_user.decidir_marketing(payload.aceita_marketing, settings.CONSENTIMENTO_VERSAO)
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    # Resposta sempre neutra: não revela se o e-mail está cadastrado nem se o envio falhou
    usuario = usuario_repo.get_by_email(db, payload.email)
    if not usuario:
        return {"message": FORGOT_PASSWORD_MESSAGE}

    recentes = reset_token_repo.count_recent(db, usuario.id, settings.RESET_REQUEST_WINDOW_MINUTES)
    if recentes >= settings.RESET_REQUEST_LIMIT:
        logger.warning("Limite de solicitações de redefinição atingido para o usuário id=%s", usuario.id)
        return {"message": FORGOT_PASSWORD_MESSAGE}

    _, token = reset_token_repo.create_reset_token(db, usuario.id)

    # Falha no envio vira log e o evento email.falhou (em send_*); a resposta continua neutra
    send_password_reset_email(to_email=usuario.email, token=token, user_name=usuario.nome, usuario_id=usuario.id)

    return {"message": FORGOT_PASSWORD_MESSAGE}


@router.get("/validate-reset-token/{token}", response_model=ValidateTokenResponse)
def validate_reset_token(token: str, db: Session = Depends(get_db)):
    reset_token = reset_token_repo.get_by_token(db, token)
    if not reset_token:
        return {"valid": False, "message": "Token de recuperação inválido ou não encontrado."}

    now_utc = datetime.now(UTC)
    expira_em = reset_token.expira_em
    if expira_em.tzinfo is None:
        expira_em = expira_em.replace(tzinfo=UTC)

    if now_utc >= expira_em:
        return {"valid": False, "message": "Link de recuperação expirado (limite de 30 minutos excedido)."}

    if reset_token.usado:
        return {"valid": False, "message": "Este link de recuperação já foi utilizado."}

    usuario = usuario_repo.get_by_id(db, reset_token.usuario_id)
    return {
        "valid": True,
        "email": usuario.email if usuario else None,
        "message": "Token válido.",
    }


@router.post("/reset-password", response_model=ResetPasswordResponse, responses={**RESET_TOKEN_INVALIDO})
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    reset_token = reset_token_repo.get_by_token(db, payload.token)
    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token de recuperação inválido ou inexistente.",
        )

    now_utc = datetime.now(UTC)
    expira_em = reset_token.expira_em
    if expira_em.tzinfo is None:
        expira_em = expira_em.replace(tzinfo=UTC)

    if now_utc >= expira_em:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="O link de recuperação expirou (validade de 30 minutos). Solicite uma nova recuperação.",
        )

    if reset_token.usado:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este link de recuperação já foi utilizado anteriormente.",
        )

    if len(payload.nova_senha) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A nova senha deve ter no mínimo 6 caracteres.",
        )

    usuario = usuario_repo.get_by_id(db, reset_token.usuario_id)
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Usuário associado ao token não encontrado.",
        )

    if not reset_token_repo.consumir(db, reset_token):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este link de recuperação já foi utilizado anteriormente.",
        )
    # Senha nova derruba todas as sessões abertas (ADR 018); o commit do update grava tudo junto
    sessoes.revogar_do_usuario(db, usuario.id)
    usuario_repo.update_password(db, usuario, payload.nova_senha)

    return {"message": "Senha redefinida com sucesso! Você já pode fazer login com a nova senha."}


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **UNAUTHORIZED,
        403: {"description": "Senha incorreta"},
        409: {"description": "A pessoa é a única dona ativa de alguma empresa"},
    },
)
def excluir_minha_conta(
    payload: ExclusaoDaContaIn, current_user: Usuario = Depends(get_current_user), db: Session = Depends(get_db)
) -> None:
    """A própria pessoa exclui a conta, confirmando a senha. Se for a única dona ativa de alguma
    empresa, recusa (409): a empresa precisa ser excluída ou ganhar outro dono antes (ADR 019)."""
    if not verify_password(payload.senha, current_user.senha_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Senha incorreta.")
    sozinha = identidade_repo.empresas_sem_outro_dono(db, current_user.id)
    if sozinha:
        nomes = ", ".join(e.nome for e in sozinha)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Você é a única pessoa dona de: {nomes}. Exclua a empresa ou passe o papel de dono antes.",
        )
    usuario_id = current_user.id
    identidade_repo.excluir_conta(db, current_user)
    db.commit()
    # Só o id, sem nome nem e-mail (ADR 019)
    registrar_evento("conta.excluida", recurso="usuario", usuario_id=usuario_id)
