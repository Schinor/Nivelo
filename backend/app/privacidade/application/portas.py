"""Portas da privacidade. Os repositórios trabalham na sessão presa ao tenant (RLS)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Protocol

from app.privacidade.domain.exclusao import ExclusaoDaEmpresa
from app.privacidade.domain.exportacao import Exportacao
from app.shared.application.contexto import TenantContext
from app.shared.domain.ids import EmpresaId


class RepositorioDeExportacoes(Protocol):
    def ha_pendente(self) -> bool: ...

    def obter(self, exportacao_id: uuid.UUID) -> Exportacao | None: ...

    def recentes(self, limite: int) -> list[Exportacao]: ...

    def salvar(self, exportacao: Exportacao) -> None: ...


class RepositorioDeExclusoes(Protocol):
    def obter(self) -> ExclusaoDaEmpresa | None: ...

    def adicionar(self, exclusao: ExclusaoDaEmpresa) -> None: ...

    def remover(self, exclusao: ExclusaoDaEmpresa) -> None: ...


class CobrancaDaEmpresa(Protocol):
    """A assinatura paga da empresa no meio de pagamento. Sem assinatura, não faz nada."""

    def cancelar_no_fim_do_periodo(self, cancelar: bool) -> None: ...


class NomeDaEmpresa(Protocol):
    def da_empresa_ativa(self, ctx: TenantContext) -> str: ...


class AvisosDaPrivacidade(Protocol):
    """E-mails pelo auth-service, que tem os endereços. Melhor esforço: a falha não desfaz nada."""

    def exclusao_agendada(self, empresa_id: EmpresaId, dia: date) -> None: ...


class LinkDeLeitura(Protocol):
    def url_para_ler(self, chave: str, validade_s: int) -> str: ...
