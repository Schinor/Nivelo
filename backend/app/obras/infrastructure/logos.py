"""O logo da empresa no banco (só a chave do objeto; a imagem fica no Garage)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.obras.infrastructure.modelos import LogoDaEmpresaModel
from app.shared.application.contexto import TenantContext


class LogosDasEmpresasSQL:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _modelo(self, ctx: TenantContext) -> LogoDaEmpresaModel | None:
        return self._session.get(LogoDaEmpresaModel, ctx.empresa_id.valor)

    def chave_do_logo(self, ctx: TenantContext) -> str | None:
        modelo = self._modelo(ctx)
        return modelo.object_key if modelo else None

    def guardar(self, ctx: TenantContext, chave: str, tamanho_bytes: int) -> str | None:
        """Grava a chave nova e devolve a anterior, para o objeto antigo ser apagado depois do commit."""
        modelo = self._modelo(ctx)
        anterior = modelo.object_key if modelo else None
        if modelo is None:
            self._session.add(
                LogoDaEmpresaModel(
                    empresa_id=ctx.empresa_id.valor,
                    object_key=chave,
                    tamanho_bytes=tamanho_bytes,
                    enviado_por=ctx.usuario_id,
                )
            )
        else:
            modelo.object_key, modelo.tamanho_bytes, modelo.enviado_por = chave, tamanho_bytes, ctx.usuario_id
        return anterior

    def remover(self, ctx: TenantContext) -> str | None:
        modelo = self._modelo(ctx)
        if modelo is None:
            return None
        self._session.delete(modelo)
        return modelo.object_key
