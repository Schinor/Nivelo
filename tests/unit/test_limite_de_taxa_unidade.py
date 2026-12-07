"""A janela deslizante do rate limit, com relógio falso (ADR 019)."""

import pytest


@pytest.fixture
def modulo(api):
    from app.shared.api import limite_de_taxa

    return limite_de_taxa


class Relogio:
    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


def test_janela_desliza_e_o_retry_after_conta_ate_a_primeira_sair(modulo):
    relogio = Relogio()
    limite = modulo.LimiteDeTaxa("t", 3, 60, relogio=relogio)
    for passo in (0, 10, 20):
        relogio.agora = 1000.0 + passo
        limite.conferir_e_registrar("k")

    relogio.agora = 1030.0
    with pytest.raises(modulo.MuitasTentativas) as erro:
        limite.conferir("k")
    assert erro.value.status_code == 429 and erro.value.headers == {"Retry-After": "30"}

    relogio.agora = 1060.0  # a primeira saiu da janela
    limite.conferir_e_registrar("k")
    with pytest.raises(modulo.MuitasTentativas):
        limite.conferir("k")


def test_chaves_sao_independentes_e_esquecer_zera_so_uma(modulo):
    limite = modulo.LimiteDeTaxa("t", 1, 60, relogio=Relogio())
    limite.registrar("a")
    limite.registrar("b")
    limite.esquecer("a")

    limite.conferir("a")
    with pytest.raises(modulo.MuitasTentativas):
        limite.conferir("b")


def test_retry_after_nunca_e_zero(modulo):
    relogio = Relogio()
    limite = modulo.LimiteDeTaxa("t", 1, 60, relogio=relogio)
    limite.registrar("k")
    relogio.agora += 59.9

    with pytest.raises(modulo.MuitasTentativas) as erro:
        limite.conferir("k")
    assert erro.value.headers == {"Retry-After": "1"}


def test_chaves_paradas_sao_varridas_da_memoria(modulo, monkeypatch):
    monkeypatch.setattr(modulo, "_LIMPAR_A_CADA", 3)
    relogio = Relogio()
    limite = modulo.LimiteDeTaxa("t", 5, 60, relogio=relogio)
    limite.registrar("velha")
    relogio.agora += 61
    limite.registrar("nova-1")
    limite.registrar("nova-2")

    assert set(limite._registros) == {"nova-1", "nova-2"}
