"""Relatório RDO em PDF: junta os diários publicados do período, os nomes e a marca da empresa,
e entrega o conteúdo pronto ao renderizador.

Só diários publicados entram, para todos os papéis (o dono também não vê rascunho no PDF). A
visibilidade da obra é a mesma das telas: o dono vê todas da empresa; encarregado e cliente, só
as obras em que são membros. Fora disso, 404.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from app.assinaturas.application.direitos import ConsultaDireitos
from app.obras.application.consultas import OcorrenciaDTO
from app.obras.domain.eventos import RelatorioEmitido
from app.obras.domain.ids import ObraId
from app.obras.domain.relatorio import PeriodoDoRelatorio
from app.shared.application.contexto import TenantContext
from app.shared.domain.ids import UsuarioId
from app.shared.domain.relogio import Relogio

# ── O que a consulta devolve ─────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ObraDoRelatorio:
    id: str
    nome: str
    logradouro: str
    cidade: str
    uf: str
    cliente_nome: str
    data_inicio: date
    previsao_termino: date
    status: str


@dataclass(frozen=True, slots=True)
class FotoDoRelatorio:
    object_key: str
    legenda: str | None
    adicionada_apos_publicacao: bool


@dataclass(frozen=True, slots=True)
class RevisaoDoRelatorio:
    em: datetime
    motivo: str


@dataclass(frozen=True, slots=True)
class DiarioDoRelatorio:
    data: date
    clima_manha: str | None
    clima_tarde: str | None
    condicao: str
    atividades: str | None
    efetivo: int
    observacoes: str | None
    autor_id: int
    publicado_em: datetime | None
    ocorrencias: list[OcorrenciaDTO]
    fotos: list[FotoDoRelatorio]
    revisoes: list[RevisaoDoRelatorio]


class ConsultaDoRelatorio(Protocol):
    def obra(self, ctx: TenantContext, obra_id: ObraId) -> ObraDoRelatorio:
        """A obra, se for visível para quem pede; senão `ObraNaoEncontrada` (404)."""
        ...

    def diarios_publicados(
        self, ctx: TenantContext, obra_id: ObraId, periodo: PeriodoDoRelatorio
    ) -> list[DiarioDoRelatorio]:
        """Os diários publicados da obra no período, do mais antigo ao mais recente, com as
        ocorrências, as fotos e as revisões de cada um."""
        ...


@dataclass(frozen=True, slots=True)
class NomesDaEmpresa:
    empresa: str
    pessoas: dict[int, str]


class ConsultaDeNomes(Protocol):
    """Nome da empresa ativa e de quem já passou pela equipe (Identidade, no auth-service)."""

    def da_empresa_ativa(self, ctx: TenantContext) -> NomesDaEmpresa: ...


class LogosDasEmpresas(Protocol):
    def chave_do_logo(self, ctx: TenantContext) -> str | None:
        """A `object_key` do logo da empresa ativa, ou None se ela não enviou um."""
        ...


# ── O que vai para o renderizador ────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ConteudoDoRelatorio:
    empresa: str
    obra: ObraDoRelatorio
    periodo: PeriodoDoRelatorio
    diarios: list[DiarioDoRelatorio]
    autores: dict[int, str]
    gerado_em: datetime
    chave_do_logo: str | None
    selo_do_nivelo: bool

    @property
    def fotos(self) -> int:
        return sum(len(d.fotos) for d in self.diarios)


class RenderizadorDeRelatorio(Protocol):
    def renderizar(self, conteudo: ConteudoDoRelatorio) -> bytes:
        """O PDF do relatório. As fotos e o logo são lidos pelas chaves e reduzidos aqui."""
        ...


@dataclass(frozen=True, slots=True)
class RelatorioGerado:
    pdf: bytes
    obra: ObraDoRelatorio
    evento: RelatorioEmitido


def emitir_relatorio(
    ctx: TenantContext,
    obra_id: ObraId,
    periodo: PeriodoDoRelatorio,
    *,
    consulta: ConsultaDoRelatorio,
    nomes: ConsultaDeNomes,
    direitos: ConsultaDireitos,
    logos: LogosDasEmpresas,
    renderizador: RenderizadorDeRelatorio,
    relogio: Relogio,
) -> RelatorioGerado:
    """Gera o PDF e devolve o evento `relatorio.emitido`, que quem chama grava na outbox."""
    obra = consulta.obra(ctx, obra_id)  # 404 antes de qualquer outra consulta
    diarios = consulta.diarios_publicados(ctx, obra_id, periodo)
    direitos_efetivos = direitos.obter(ctx.empresa_id).direitos
    chave_do_logo = logos.chave_do_logo(ctx) if direitos_efetivos.logo_no_relatorio else None
    nomes_da_empresa = nomes.da_empresa_ativa(ctx)
    conteudo = ConteudoDoRelatorio(
        empresa=nomes_da_empresa.empresa,
        obra=obra,
        periodo=periodo,
        diarios=diarios,
        autores=nomes_da_empresa.pessoas,
        gerado_em=relogio.agora(),
        chave_do_logo=chave_do_logo,
        selo_do_nivelo=direitos_efetivos.selo_do_nivelo_no_relatorio,
    )
    pdf = renderizador.renderizar(conteudo)
    evento = RelatorioEmitido(
        empresa_id=ctx.empresa_id,
        ator_id=UsuarioId(ctx.usuario_id),
        obra_id=obra_id,
        de=periodo.de,
        ate=periodo.ate,
        diarios=len(diarios),
        fotos=conteudo.fotos,
        com_logo=chave_do_logo is not None,
    )
    return RelatorioGerado(pdf=pdf, obra=obra, evento=evento)
