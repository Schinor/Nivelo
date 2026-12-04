from datetime import UTC, datetime

from sqlalchemy import Boolean, Index, Integer, String, false, text
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.core.database import Base
from app.core.tipos import MomentoUTC


class Usuario(Base):
    __tablename__ = "usuarios"
    # E-mail único sem distinguir maiúsculas: o PostgreSQL compara texto com diferença de caixa
    __table_args__ = (Index("uq_usuarios_email_lower", text("lower(email)"), unique=True),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nome: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(150), nullable=False)
    senha_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(MomentoUTC(), default=lambda: datetime.now(UTC))

    # Admin da plataforma: não pertence a empresa nenhuma e não lê dados de obras (ADR 004)
    admin_plataforma: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())

    # Consentimento de marketing (LGPD): opt-in, com a data e a versão do texto da última decisão
    aceita_marketing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    consentimento_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    consentimento_versao: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Aceite dos termos de uso e da política de privacidade (ADR 019): quando e qual versão.
    # Nulo só nas contas de antes da Fase 19.
    termos_aceitos_em: Mapped[datetime | None] = mapped_column(MomentoUTC(), nullable=True)
    termos_versao: Mapped[str | None] = mapped_column(String(20), nullable=True)

    reset_tokens = relationship("ResetToken", back_populates="usuario", cascade="all, delete-orphan")
    # O ORM apaga os vínculos (o banco também tem ON DELETE CASCADE)
    vinculos = relationship("Vinculo", cascade="all, delete-orphan")

    def decidir_marketing(self, aceita: bool, versao: str) -> None:
        """Registra a decisão (aceite ou recusa), quando ela foi tomada e o texto que a pessoa viu."""
        self.aceita_marketing = aceita
        self.consentimento_em = datetime.now(UTC)
        self.consentimento_versao = versao

    def aceitar_termos(self, versao: str) -> None:
        self.termos_aceitos_em = datetime.now(UTC)
        self.termos_versao = versao

    @validates("email")
    def _email_em_minusculas(self, _chave: str, email: str) -> str:
        return email.strip().lower()

    @property
    def admin(self) -> bool:
        return bool(self.admin_plataforma)
