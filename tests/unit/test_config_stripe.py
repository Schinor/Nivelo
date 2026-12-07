"""O modo do Stripe é escolhido de propósito (Fase 19): sem STRIPE_MODO_LIVE, só a chave de teste;
com ele, só a de produção. As chaves são montadas por partes para a busca por segredos do
repositório continuar vazia."""

import pytest


def _chave(tipo: str, modo: str) -> str:
    return "_".join((tipo, modo, "51Abc"))


@pytest.fixture
def criar(api):
    config = api("app.core.config")

    def criar(chave, live=False):
        return config.Settings(DATABASE_URL="sqlite://", SECRET_KEY="x", STRIPE_SECRET_KEY=chave, STRIPE_MODO_LIVE=live)

    return criar


@pytest.mark.parametrize("tipo", ["sk", "rk"])
def test_sem_o_modo_live_recusa_chave_de_producao(criar, tipo):
    with pytest.raises(ValueError, match="só aceita a chave de teste"):
        criar(_chave(tipo, "live"))


@pytest.mark.parametrize("chave", [_chave("sk", "test"), _chave("rk", "test"), ""])
def test_sem_o_modo_live_aceita_chave_de_teste_ou_vazia(criar, chave):
    assert criar(chave).STRIPE_SECRET_KEY == chave


@pytest.mark.parametrize("tipo", ["sk", "rk"])
def test_com_o_modo_live_aceita_so_a_chave_de_producao(criar, tipo):
    assert criar(_chave(tipo, "live"), live=True).STRIPE_MODO_LIVE is True
    with pytest.raises(ValueError, match="exige a chave de produção"):
        criar(_chave(tipo, "test"), live=True)


def test_modo_live_sem_chave_nenhuma_sobe_sem_stripe(criar):
    assert criar("", live=True).stripe_configurado is False
