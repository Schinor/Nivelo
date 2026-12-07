"""Adaptador da porta `CobrancaDaEmpresa`: a assinatura da empresa no Stripe."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

from app.assinaturas.domain.planos import StatusAssinatura
from app.assinaturas.infrastructure.modelos import AssinaturaModel
from app.assinaturas.infrastructure.stripe_gateway import StripeGateway
from app.shared.application.erros import DependenciaIndisponivel
from app.shared.domain.ids import EmpresaId

_ENCERRADAS = {StatusAssinatura.CANCELED.value, StatusAssinatura.INCOMPLETE_EXPIRED.value}

FabricaDoGateway = Callable[[], StripeGateway | None]


class CobrancaNoStripe:
    def __init__(self, session: Session, empresa_id: EmpresaId, gateway: FabricaDoGateway) -> None:
        self._session = session
        self._empresa_id = empresa_id
        self._gateway = gateway

    def _assinatura(self) -> AssinaturaModel | None:
        return self._session.get(AssinaturaModel, self._empresa_id.valor)

    def _exigir_gateway(self) -> StripeGateway:
        gateway = self._gateway()
        if gateway is None:
            raise DependenciaIndisponivel("Pagamentos não configurados neste ambiente.")
        return gateway

    def cancelar_no_fim_do_periodo(self, cancelar: bool) -> None:
        assinatura = self._assinatura()
        if assinatura is None or not assinatura.stripe_subscription_id or assinatura.status in _ENCERRADAS:
            return
        self._exigir_gateway().agendar_cancelamento(assinatura.stripe_subscription_id, cancelar)
        # O webhook confirma depois; a tela já mostra a renovação desligada
        assinatura.cancelar_no_fim = cancelar

    def excluir_cliente(self) -> None:
        assinatura = self._assinatura()
        if assinatura is None or not assinatura.stripe_customer_id:
            return
        self._exigir_gateway().excluir_cliente(assinatura.stripe_customer_id)
