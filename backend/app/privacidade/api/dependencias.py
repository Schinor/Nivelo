"""Dependências da privacidade: trocadas por dublês nos testes (`app.dependency_overrides`)."""

from __future__ import annotations

from app.assinaturas.infrastructure.stripe_gateway import StripeGateway
from app.core.config import settings
from app.privacidade.infrastructure.auth_service import AuthServiceDaPrivacidade, NomesDaEmpresa
from app.privacidade.infrastructure.bucket import BucketDaPrivacidade
from app.privacidade.infrastructure.cobranca import FabricaDoGateway
from app.shared.domain.relogio import Relogio, RelogioDoSistema


def gateway_ou_nada() -> StripeGateway | None:
    """Sem a chave do Stripe (dev), nenhuma empresa tem assinatura paga para mexer."""
    if not settings.STRIPE_SECRET_KEY:
        return None
    return StripeGateway(settings.STRIPE_SECRET_KEY, settings.STRIPE_WEBHOOK_SECRET, settings.FRONTEND_URL)


def fabrica_do_gateway() -> FabricaDoGateway:
    return gateway_ou_nada


def bucket_da_privacidade() -> BucketDaPrivacidade:
    return BucketDaPrivacidade()


def nomes_da_empresa() -> NomesDaEmpresa:
    return NomesDaEmpresa()


def avisos_da_privacidade() -> AuthServiceDaPrivacidade:
    return AuthServiceDaPrivacidade()


def relogio() -> Relogio:
    return RelogioDoSistema()
