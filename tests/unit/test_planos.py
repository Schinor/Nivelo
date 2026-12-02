"""Planos, direitos efetivos por status e a política de obras ativas (Parte A.7)."""

import pytest


@pytest.fixture
def p(api):
    return api("app.assinaturas.domain.planos")


@pytest.mark.parametrize("plano", ["free", "pro", "construtora"])
@pytest.mark.parametrize(
    "status, vale",
    [
        ("active", True),
        ("trialing", True),
        ("past_due", False),
        ("unpaid", False),
        ("canceled", False),
        ("incomplete", False),
        ("incomplete_expired", False),
        ("paused", False),
        ("status_que_nao_existe", False),
    ],
)
def test_direitos_do_plano_pago_so_valem_com_pagamento_em_dia(p, plano, status, vale):
    efetivos = p.direitos_efetivos(p.Plano(plano), p.StatusAssinatura.de_texto(status))
    esperado = p.Plano(plano) if vale else p.Plano.FREE
    assert efetivos.plano is esperado
    assert efetivos.direitos == p.DIREITOS_DO_PLANO[esperado]


def test_tabela_de_direitos(p):
    D = p.DIREITOS_DO_PLANO
    assert (
        D[p.Plano.FREE].max_obras_ativas,
        D[p.Plano.FREE].max_fotos_por_obra,
        D[p.Plano.FREE].max_membros_equipe,
    ) == (
        1,
        30,
        2,
    )
    assert D[p.Plano.PRO].max_obras_ativas is None and D[p.Plano.PRO].max_membros_equipe == 5
    assert D[p.Plano.CONSTRUTORA].max_membros_equipe is None and D[p.Plano.CONSTRUTORA].logo_no_relatorio


def test_free_com_uma_obra_ativa_nao_cria_a_segunda(p):
    free = p.direitos_efetivos(p.Plano.FREE, p.StatusAssinatura.ACTIVE)
    p.PoliticaDePlano.exigir_vaga_de_obra_ativa(free, 0)  # passa
    with pytest.raises(p.LimiteDoPlanoExcedido) as erro:
        p.PoliticaDePlano.exigir_vaga_de_obra_ativa(free, 1)
    e = erro.value
    assert e.status == 402 and e.codigo == "plano-limite-excedido"
    assert e.titulo == "Limite do plano Free atingido"
    assert e.mensagem == (
        "O plano Free permite 1 obra ativa e você já tem 1. "
        "Conclua ou pause uma obra, ou assine o Pro para ter obras ilimitadas."
    )
    assert e.extras() == {
        "limite": 1,
        "atual": 1,
        "plano_atual": "free",
        "plano_sugerido": "pro",
        "acao": "/assinatura",
    }


def test_pro_ativo_tem_obras_ilimitadas_e_pro_inadimplente_cai_no_free(p):
    pro = p.direitos_efetivos(p.Plano.PRO, p.StatusAssinatura.ACTIVE)
    p.PoliticaDePlano.exigir_vaga_de_obra_ativa(pro, 500)
    atrasado = p.direitos_efetivos(p.Plano.PRO, p.StatusAssinatura.PAST_DUE)
    with pytest.raises(p.LimiteDoPlanoExcedido):
        p.PoliticaDePlano.exigir_vaga_de_obra_ativa(atrasado, 1)


def test_equipe_no_limite_do_free_sugere_o_pro():
    from app.assinaturas.domain.planos import LimiteDoPlanoExcedido, Plano, PoliticaDePlano, direitos_efetivos
    from app.assinaturas.domain.planos import StatusAssinatura as S

    free = direitos_efetivos(Plano.FREE, S.ACTIVE)
    PoliticaDePlano.exigir_vaga_na_equipe(free, 1)
    with pytest.raises(LimiteDoPlanoExcedido) as erro:
        PoliticaDePlano.exigir_vaga_na_equipe(free, 2)
    assert erro.value.limite == 2 and erro.value.plano_sugerido is Plano.PRO


def test_construtora_nao_tem_limite_de_equipe():
    from app.assinaturas.domain.planos import Plano, PoliticaDePlano, direitos_efetivos
    from app.assinaturas.domain.planos import StatusAssinatura as S

    PoliticaDePlano.exigir_vaga_na_equipe(direitos_efetivos(Plano.CONSTRUTORA, S.ACTIVE), 500)


# ── Logo no relatório (Fase 18): recurso do Construtora, não um limite ──────


@pytest.mark.parametrize("plano", ["free", "pro"])
def test_logo_fora_do_construtora_responde_402_sugerindo_o_construtora(p, plano):
    with pytest.raises(p.RecursoForaDoPlano) as erro:
        p.PoliticaDePlano.exigir_logo_no_relatorio(p.direitos_efetivos(p.Plano(plano), p.StatusAssinatura.ACTIVE))
    assert erro.value.status == 402 and erro.value.codigo == "plano-recurso-indisponivel"
    assert erro.value.extras() == {"plano_atual": plano, "plano_sugerido": "construtora", "acao": "/assinatura"}


def test_construtora_em_dia_pode_usar_o_logo(p):
    p.PoliticaDePlano.exigir_logo_no_relatorio(p.direitos_efetivos(p.Plano.CONSTRUTORA, p.StatusAssinatura.ACTIVE))


def test_construtora_inadimplente_perde_o_logo(p):
    with pytest.raises(p.RecursoForaDoPlano):
        p.PoliticaDePlano.exigir_logo_no_relatorio(
            p.direitos_efetivos(p.Plano.CONSTRUTORA, p.StatusAssinatura.PAST_DUE)
        )
