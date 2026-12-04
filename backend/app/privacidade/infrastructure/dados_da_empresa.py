"""Os dados de uma empresa no schema `api`: o ZIP da exportação e a purga da exclusão.

As duas rodam na sessão presa ao tenant: a rede de segurança do ORM e a RLS garantem que só as
linhas da empresa entram (ou saem), mesmo se uma consulta daqui esquecer o filtro.
"""

from __future__ import annotations

import json
import uuid
import zipfile
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from typing import Any, BinaryIO, Protocol

from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from app.assinaturas.infrastructure.modelos import AssinaturaModel
from app.obras.infrastructure.modelos import (
    ComentarioModel,
    DiarioFotoModel,
    DiarioModel,
    DiarioRevisaoModel,
    LogoDaEmpresaModel,
    ObraMembroModel,
    ObraModel,
    OcorrenciaModel,
)
from app.privacidade.infrastructure.modelos import ExclusaoDaEmpresaModel, ExportacaoModel
from app.shared.domain.ids import EmpresaId

# O que entra na exportação, um JSON por tabela
EXPORTADAS: tuple[tuple[str, type[Any]], ...] = (
    ("obras", ObraModel),
    ("obra_membros", ObraMembroModel),
    ("diarios", DiarioModel),
    ("ocorrencias", OcorrenciaModel),
    ("diario_fotos", DiarioFotoModel),
    ("diario_revisoes", DiarioRevisaoModel),
    ("comentarios", ComentarioModel),
    ("assinatura", AssinaturaModel),
    ("logo", LogoDaEmpresaModel),
)

# A ordem da purga respeita as chaves estrangeiras (filhos antes dos pais)
PURGADAS: tuple[type[Any], ...] = (
    ComentarioModel,
    DiarioFotoModel,
    DiarioRevisaoModel,
    OcorrenciaModel,
    DiarioModel,
    ObraMembroModel,
    ObraModel,
    LogoDaEmpresaModel,
    ExportacaoModel,
    AssinaturaModel,
    ExclusaoDaEmpresaModel,
)

LEIAME = """Exportação dos dados da empresa no Nivelo
==========================================

Gerada em {gerada_em} (UTC).

dados/      um arquivo JSON por tabela, com todas as linhas da empresa
            (obras, membros, diários, ocorrências, fotos, revisões, comentários,
            assinatura e logo). Datas em ISO 8601, momentos em UTC.
pessoas.json  o nome de cada pessoa que aparece nos dados (autor_id, usuario_id).
arquivos/   as fotos dos diários e o logo, com o mesmo caminho do campo object_key.

{faltando}"""


class LeitorDoBucket(Protocol):
    def pedacos(self, chave: str) -> Iterator[bytes] | None: ...


def _valor(valor: object) -> object:
    if isinstance(valor, datetime | date):
        return valor.isoformat()
    if isinstance(valor, uuid.UUID | Decimal):
        return str(valor)
    return valor


def _linhas(session: Session, modelo: type[Any]) -> list[dict[str, object]]:
    colunas = [c.key for c in inspect(modelo).column_attrs]
    return [{c: _valor(getattr(m, c)) for c in colunas} for m in session.scalars(select(modelo))]


def _no_zip(chave: str, empresa_id: EmpresaId) -> str:
    return "arquivos/" + chave.removeprefix(f"empresas/{empresa_id}/")


def montar_zip(
    session: Session,
    empresa_id: EmpresaId,
    bucket: LeitorDoBucket,
    destino: BinaryIO,
    pessoas: dict[int, str],
    agora: datetime,
) -> int:
    """Escreve o ZIP em `destino` (um arquivo em disco) e devolve quantos arquivos ele tem."""
    arquivos = 0
    faltando: list[str] = []
    with zipfile.ZipFile(destino, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        chaves: list[str] = []
        for nome, modelo in EXPORTADAS:
            linhas = _linhas(session, modelo)
            zf.writestr(f"dados/{nome}.json", json.dumps(linhas, ensure_ascii=False, indent=2))
            arquivos += 1
            if modelo in (DiarioFotoModel, LogoDaEmpresaModel):
                chaves.extend(str(linha["object_key"]) for linha in linhas)
        zf.writestr(
            "pessoas.json",
            json.dumps([{"id": i, "nome": n} for i, n in sorted(pessoas.items())], ensure_ascii=False, indent=2),
        )
        arquivos += 1
        for chave in chaves:
            pedacos = bucket.pedacos(chave)
            if pedacos is None:
                faltando.append(chave)
                continue
            # As fotos já são JPEG/PNG: guardar sem comprimir de novo
            info = zipfile.ZipInfo(_no_zip(chave, empresa_id), date_time=agora.timetuple()[:6])
            with zf.open(info, "w", force_zip64=True) as saida:
                for pedaco in pedacos:
                    saida.write(pedaco)
            arquivos += 1
        aviso = ""
        if faltando:
            aviso = "Arquivos que não estavam no armazenamento:\n" + "\n".join(f"- {c}" for c in faltando) + "\n"
        zf.writestr("LEIAME.txt", LEIAME.format(gerada_em=agora.isoformat(timespec="seconds"), faltando=aviso))
        arquivos += 1
    return arquivos


def purgar(session: Session, empresa_id: EmpresaId) -> None:
    """Apaga as linhas da empresa em todas as tabelas de domínio, na transação corrente."""
    for modelo in PURGADAS:
        session.execute(delete(modelo).where(modelo.empresa_id == empresa_id.valor))
