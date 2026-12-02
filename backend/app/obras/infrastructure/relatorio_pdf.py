"""Renderizador do relatório RDO: template Jinja em HTML, PDF pelo WeasyPrint.

As fotos e o logo são lidos do Garage pelas chaves, reduzidos e embutidos como `data:`. O
WeasyPrint só aceita `data:`, então o HTML não busca nada na rede nem no disco, mesmo que um
texto do diário traga uma URL.
"""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML, URLFetcher

from app.obras.application.relatorio import ConteudoDoRelatorio, DiarioDoRelatorio
from app.obras.infrastructure.imagens import ImagemInvalida, reduzir_para_o_pdf
from app.shared.domain.relogio import FUSO_DO_NEGOCIO

logger = logging.getLogger("nivelo.api.relatorio")

PASTA_DOS_TEMPLATES = Path(__file__).parent / "templates"

DIAS_DA_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
TEMPO = {"ensolarado": "Ensolarado", "nublado": "Nublado", "chuvoso": "Chuvoso", "tempestade": "Tempestade"}
CONDICAO = {"praticavel": "Praticável", "impraticavel": "Impraticável"}
OCORRENCIA = {
    "chuva": "Chuva",
    "falta_de_material": "Falta de material",
    "pedido_do_cliente": "Pedido do cliente",
    "acidente": "Acidente",
    "outro": "Outro",
}
STATUS_DA_OBRA = {"ativa": "Ativa", "pausada": "Pausada", "concluida": "Concluída"}


class LeitorDeObjetos(Protocol):
    def ler(self, chave: str) -> bytes | None: ...


@dataclass(frozen=True, slots=True)
class FotoPronta:
    src: str | None  # None: o objeto sumiu do bucket ou não é uma imagem válida
    legenda: str | None
    adicionada_apos_publicacao: bool


def _data(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _data_com_dia(d: date) -> str:
    return f"{DIAS_DA_SEMANA[d.weekday()]}, {_data(d)}"


def _momento(m: datetime) -> str:
    local = m.astimezone(FUSO_DO_NEGOCIO)
    return f"{_data(local.date())} às {local:%H:%M}"


def _data_uri(dados: bytes, tipo: str) -> str:
    return f"data:{tipo};base64,{base64.b64encode(dados).decode('ascii')}"


def _ambiente() -> Environment:
    ambiente = Environment(
        loader=FileSystemLoader(PASTA_DOS_TEMPLATES),
        autoescape=select_autoescape(["html", "j2"], default_for_string=True),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    ambiente.filters.update(data=_data, data_com_dia=_data_com_dia, momento=_momento)
    ambiente.globals.update(TEMPO=TEMPO, CONDICAO=CONDICAO, OCORRENCIA=OCORRENCIA, STATUS_DA_OBRA=STATUS_DA_OBRA)
    return ambiente


_AMBIENTE = _ambiente()


class RenderizadorWeasyPrint:
    def __init__(self, objetos: LeitorDeObjetos) -> None:
        self._objetos = objetos

    def _imagem(self, chave: str, reduzir: bool) -> str | None:
        try:
            dados = self._objetos.ler(chave)
            if dados is None:
                logger.warning("relatório: objeto %s não está no bucket", chave)
                return None
            return _data_uri(reduzir_para_o_pdf(dados), "image/jpeg") if reduzir else _data_uri(dados, "image/png")
        except ImagemInvalida:
            logger.warning("relatório: objeto %s não é uma imagem válida", chave)
            return None

    def _fotos(self, diario: DiarioDoRelatorio) -> list[FotoPronta]:
        # Uma foto por vez: só a versão reduzida fica na memória até o fim da renderização
        return [
            FotoPronta(self._imagem(f.object_key, reduzir=True), f.legenda, f.adicionada_apos_publicacao)
            for f in diario.fotos
        ]

    def html(self, conteudo: ConteudoDoRelatorio) -> str:
        logo = self._imagem(conteudo.chave_do_logo, reduzir=False) if conteudo.chave_do_logo else None
        return _AMBIENTE.get_template("relatorio.html.j2").render(
            c=conteudo,
            logo=logo,
            diarios=[(d, self._fotos(d)) for d in conteudo.diarios],
        )

    def renderizar(self, conteudo: ConteudoDoRelatorio) -> bytes:
        documento = HTML(string=self.html(conteudo), url_fetcher=URLFetcher(allowed_protocols={"data"}))
        pdf = documento.write_pdf()
        if pdf is None:  # pragma: no cover - sem `target`, o WeasyPrint sempre devolve os bytes
            raise RuntimeError("o WeasyPrint não devolveu o PDF")
        return bytes(pdf)
