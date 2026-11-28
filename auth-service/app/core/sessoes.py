"""Sessões com refresh token rotativo (ADR 018).

- `emitir` cria o primeiro refresh de uma família (login);
- `girar` troca um refresh válido por um novo da mesma família (refresh, troca de empresa);
- reusar um refresh já usado revoga a família inteira e emite `sessao.reuso_detectado`;
- `revogar_familia` (logout) e `revogar_do_usuario` (senha nova) encerram sessões.

O token em claro só sai daqui para a API, que o põe no cookie; o banco guarda o SHA-256.
"""

import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.eventos import registrar_evento
from app.core.ids import uuid7
from app.core.security import hash_de_token
from app.models.empresa import Vinculo
from app.models.refresh_token import RefreshToken
from app.models.usuario import Usuario
from app.repositories import identidade_repo

logger = logging.getLogger("auth-service.sessoes")


class RefreshInvalido(Exception):
    """Refresh inexistente, expirado, revogado, reusado ou de um vínculo que não vale mais."""


@dataclass(frozen=True)
class SessaoGirada:
    usuario: Usuario
    vinculo: Vinculo | None
    refresh_token: str


def _agora() -> datetime:
    return datetime.now(UTC)


def _como_utc(momento: datetime) -> datetime:
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def _nova_linha(
    db: Session, usuario_id: int, familia_id: uuid.UUID, empresa_id: uuid.UUID | None, user_agent: str | None
) -> str:
    token = secrets.token_urlsafe(32)  # 256 bits
    db.add(
        RefreshToken(
            id=uuid7(),
            usuario_id=usuario_id,
            familia_id=familia_id,
            empresa_id=empresa_id,
            token_hash=hash_de_token(token),
            expira_em=_agora() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    return token


def emitir(db: Session, usuario: Usuario, vinculo: Vinculo | None, user_agent: str | None = None) -> str:
    """Primeiro refresh de uma família nova (login). Faz commit."""
    token = _nova_linha(db, usuario.id, uuid7(), vinculo.empresa_id if vinculo else None, user_agent)
    db.commit()
    return token


def _revogar(db: Session, *condicoes) -> int:  # type: ignore[no-untyped-def]
    resultado = db.execute(
        update(RefreshToken)
        .where(*condicoes, RefreshToken.revogado_em.is_(None))
        .values(revogado_em=_agora())
        .execution_options(synchronize_session=False)
    )
    return resultado.rowcount  # type: ignore[attr-defined, no-any-return]


def girar(
    db: Session,
    token: str,
    user_agent: str | None = None,
    empresa_id: uuid.UUID | None = None,
    usuario_id: int | None = None,
) -> SessaoGirada:
    """Troca um refresh válido por um novo da mesma família. Faz commit.

    `empresa_id` troca a empresa da sessão (o vínculo é conferido); sem ele, continua a mesma.
    `usuario_id`, quando informado (troca de empresa com JWT), exige que o refresh seja dele.
    Levanta `RefreshInvalido` em qualquer recusa.
    """
    atual = db.scalars(
        select(RefreshToken).where(RefreshToken.token_hash == hash_de_token(token)).with_for_update()
    ).one_or_none()
    if atual is None:
        raise RefreshInvalido("refresh desconhecido")
    if usuario_id is not None and atual.usuario_id != usuario_id:
        db.rollback()
        raise RefreshInvalido("refresh de outro usuário")
    if atual.revogado_em is not None:
        db.rollback()
        raise RefreshInvalido("refresh revogado")
    if atual.usado_em is not None:
        # Alguém apresentou um refresh que já foi trocado: a família inteira cai
        familia, usuario_id = atual.familia_id, atual.usuario_id
        _revogar(db, RefreshToken.familia_id == familia)
        db.commit()
        logger.warning("refresh reusado: família %s do usuario_id=%s revogada", familia, usuario_id)
        registrar_evento("sessao.reuso_detectado", recurso="sessao", detalhes=str(familia), usuario_id=usuario_id)
        raise RefreshInvalido("refresh reusado")
    if _como_utc(atual.expira_em) <= _agora():
        db.rollback()
        raise RefreshInvalido("refresh expirado")

    usuario = db.get(Usuario, atual.usuario_id)
    if usuario is None:  # pragma: no cover - a FK apaga os refreshes junto com o usuário
        raise RefreshInvalido("usuário removido")

    destino = empresa_id if empresa_id is not None else atual.empresa_id
    vinculo = None
    if destino is not None and not usuario.admin_plataforma:
        vinculo = identidade_repo.vinculo(db, usuario.id, destino)
        if vinculo is None or not vinculo.ativo:
            # Vínculo desativado ou removido: a sessão daquela empresa acaba aqui
            _revogar(db, RefreshToken.familia_id == atual.familia_id)
            db.commit()
            raise RefreshInvalido("vínculo inativo")

    atual.usado_em = _agora()
    novo = _nova_linha(db, usuario.id, atual.familia_id, vinculo.empresa_id if vinculo else None, user_agent)
    db.commit()
    return SessaoGirada(usuario=usuario, vinculo=vinculo, refresh_token=novo)


def revogar_familia(db: Session, token: str) -> int | None:
    """Logout: revoga a família do refresh. Devolve o usuario_id, ou None se o token não existe."""
    linha = db.scalars(select(RefreshToken).where(RefreshToken.token_hash == hash_de_token(token))).one_or_none()
    if linha is None:
        return None
    _revogar(db, RefreshToken.familia_id == linha.familia_id)
    db.commit()
    return linha.usuario_id


def revogar_do_usuario(db: Session, usuario_id: int) -> int:
    """Senha nova: todas as sessões do usuário caem. Não faz commit (vai junto com a troca)."""
    return _revogar(db, RefreshToken.usuario_id == usuario_id)
