from datetime import datetime

from pydantic import BaseModel, ConfigDict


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
