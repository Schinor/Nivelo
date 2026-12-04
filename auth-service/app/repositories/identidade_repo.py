"""Empresas, vínculos e o vínculo ativo do login."""

import uuid
from collections import defaultdict

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from app.models.convite import Convite
from app.models.empresa import Empresa, Vinculo
from app.models.refresh_token import RefreshToken
from app.models.reset_token import ResetToken
from app.models.usuario import Usuario


def vinculos_ativos(db: Session, usuario_id: int) -> list[Vinculo]:
    """Vínculos ativos do usuário, do mais recente para o mais antigo."""
    consulta = (
        select(Vinculo)
        .where(Vinculo.usuario_id == usuario_id, Vinculo.ativo.is_(True))
        .order_by(Vinculo.criado_em.desc())
    )
    return list(db.scalars(consulta).unique())


def vinculo(db: Session, usuario_id: int, empresa_id: uuid.UUID) -> Vinculo | None:
    return db.get(Vinculo, (usuario_id, empresa_id))


def vinculo_para_login(db: Session, usuario_id: int) -> Vinculo | None:
    """Com vários vínculos, o login escolhe o mais recente (a troca é por /empresa-ativa)."""
    ativos = vinculos_ativos(db, usuario_id)
    return ativos[0] if ativos else None


def documento_em_uso(db: Session, documento: str) -> bool:
    return db.scalar(select(Empresa.id).where(Empresa.documento == documento)) is not None


def criar_empresa_com_dono(db: Session, usuario_id: int, nome: str, tipo_pessoa: str, documento: str | None) -> Vinculo:
    """Cria a empresa e o vínculo `dono` na transação corrente (quem chama faz o commit)."""
    empresa = Empresa(nome=nome, tipo_pessoa=tipo_pessoa, documento=documento)
    db.add(empresa)
    db.flush()
    novo = Vinculo(usuario_id=usuario_id, empresa_id=empresa.id, papel="dono", empresa=empresa)
    db.add(novo)
    db.flush()
    return novo


def contas_da_plataforma(db: Session) -> tuple[list[tuple[Empresa, list[int]]], list[Usuario]]:
    """Todas as empresas com quem tem vínculo ativo em cada uma, e todas as contas."""
    usuarios_por_empresa: dict[uuid.UUID, list[int]] = defaultdict(list)
    vinculos = db.execute(select(Vinculo.empresa_id, Vinculo.usuario_id).where(Vinculo.ativo.is_(True)))
    for empresa_id, usuario_id in vinculos:
        usuarios_por_empresa[empresa_id].append(usuario_id)
    empresas = db.scalars(select(Empresa)).all()
    return [(e, usuarios_por_empresa[e.id]) for e in empresas], list(db.scalars(select(Usuario)))


def equipe(db: Session, empresa_id: uuid.UUID) -> list[tuple[Vinculo, Usuario]]:
    """Vínculos ativos da empresa com o usuário de cada um, por papel e nome."""
    consulta = (
        select(Vinculo, Usuario)
        .join(Usuario, Usuario.id == Vinculo.usuario_id)
        .where(Vinculo.empresa_id == empresa_id, Vinculo.ativo.is_(True))
        .order_by(Vinculo.papel, Usuario.nome)
    )
    return [(v, u) for v, u in db.execute(consulta).unique()]


def nomes_da_empresa(db: Session, empresa_id: uuid.UUID) -> tuple[Empresa, list[Usuario]] | None:
    """A empresa e quem já teve vínculo com ela, ativo ou não: o relatório mostra o nome de quem
    registrou um diário mesmo depois que a pessoa saiu da equipe."""
    empresa = db.get(Empresa, empresa_id)
    if empresa is None:
        return None
    consulta = (
        select(Usuario)
        .join(Vinculo, Vinculo.usuario_id == Usuario.id)
        .where(Vinculo.empresa_id == empresa_id)
        .order_by(Usuario.id)
    )
    return empresa, list(db.scalars(consulta))


def empresas_sem_outro_dono(db: Session, usuario_id: int) -> list[Empresa]:
    """Empresas em que a pessoa é a única dona ativa: a conta dela não pode sair antes (ADR 019)."""
    outro = aliased(Vinculo)
    outros_donos = (
        select(func.count())
        .select_from(outro)
        .where(
            outro.empresa_id == Vinculo.empresa_id,
            outro.usuario_id != usuario_id,
            outro.papel == "dono",
            outro.ativo.is_(True),
        )
        .scalar_subquery()
    )
    consulta = (
        select(Empresa)
        .join(Vinculo, Vinculo.empresa_id == Empresa.id)
        .where(Vinculo.usuario_id == usuario_id, Vinculo.papel == "dono", Vinculo.ativo.is_(True), outros_donos == 0)
        .order_by(Empresa.nome)
    )
    return list(db.scalars(consulta))


def excluir_empresa(db: Session, empresa_id: uuid.UUID) -> bool:
    """Apaga a empresa com os convites, os vínculos e as sessões dela, na transação corrente.
    As contas das pessoas continuam. Os deletes explícitos não dependem do CASCADE do banco."""
    if db.get(Empresa, empresa_id) is None:
        return False
    db.execute(delete(RefreshToken).where(RefreshToken.empresa_id == empresa_id))
    db.execute(delete(Convite).where(Convite.empresa_id == empresa_id))
    db.execute(delete(Vinculo).where(Vinculo.empresa_id == empresa_id))
    db.execute(delete(Empresa).where(Empresa.id == empresa_id))
    return True


def excluir_conta(db: Session, usuario: Usuario) -> None:
    """Apaga a conta com as sessões, os tokens de senha, os vínculos e os convites que ela criou
    (`convites.criado_por` não tem CASCADE), na transação corrente."""
    db.execute(delete(Convite).where(Convite.criado_por == usuario.id))
    db.execute(delete(RefreshToken).where(RefreshToken.usuario_id == usuario.id))
    db.execute(delete(ResetToken).where(ResetToken.usuario_id == usuario.id))
    db.execute(delete(Vinculo).where(Vinculo.usuario_id == usuario.id))
    db.delete(usuario)
