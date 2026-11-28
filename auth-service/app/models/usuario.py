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

    reset_tokens = relationship("ResetToken", back_populates="usuario", cascade="all, delete-orphan")
    # O ORM apaga os vínculos (o banco também tem ON DELETE CASCADE)
    vinculos = relationship("Vinculo", cascade="all, delete-orphan")

    @validates("email")
    def _email_em_minusculas(self, _chave: str, email: str) -> str:
        return email.strip().lower()

    @property
    def admin(self) -> bool:
        return bool(self.admin_plataforma)
