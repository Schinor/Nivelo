from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UsuarioOut(BaseModel):
    id: int
    nome: str
    email: str
    admin: bool = False
    criado_em: datetime | None = None
    aceita_marketing: bool = False
    consentimento_em: datetime | None = None
    consentimento_versao: str | None = None
    termos_aceitos_em: datetime | None = None
    termos_versao: str | None = None

    model_config = ConfigDict(from_attributes=True)


class ConsentimentoIn(BaseModel):
    aceita_marketing: bool


class ExclusaoDaContaIn(BaseModel):
    """A senha atual confirma que é a própria pessoa (ADR 019)."""

    senha: str = Field(min_length=1, max_length=72)
