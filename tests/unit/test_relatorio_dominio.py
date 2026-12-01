"""Relatório RDO: período, evento e a regra do logo no plano (domínio, sem banco)."""

import uuid
from datetime import date

import pytest


@pytest.fixture
def m(api):
    class Modulos:
        planos = api("app.assinaturas.domain.planos")
        relatorio = api("app.obras.domain.relatorio")
        eventos = api("app.obras.domain.eventos")
        ids_obras = api("app.obras.domain.ids")
        ids = api("app.shared.domain.ids")

    return Modulos


def test_periodo_de_31_dias_vale_com_os_dois_extremos_incluidos(m):
    assert m.relatorio.PeriodoDoRelatorio(date(2026, 12, 1), date(2026, 12, 31)).dias == 31


def test_periodo_de_um_dia_so_vale(m):
    assert m.relatorio.PeriodoDoRelatorio(date(2026, 12, 1), date(2026, 12, 1)).dias == 1


def test_periodo_de_32_dias_e_recusado_com_422(m):
    with pytest.raises(m.relatorio.PeriodoDoRelatorioInvalido) as erro:
        m.relatorio.PeriodoDoRelatorio(date(2026, 12, 1), date(2027, 1, 1))
    assert erro.value.status == 422 and "32" in erro.value.mensagem


def test_data_final_antes_da_inicial_e_recusada(m):
    with pytest.raises(m.relatorio.PeriodoDoRelatorioInvalido):
        m.relatorio.PeriodoDoRelatorio(date(2026, 12, 2), date(2026, 12, 1))


def test_evento_do_relatorio_leva_periodo_e_contagens(m):
    evento = m.eventos.RelatorioEmitido(
        empresa_id=m.ids.EmpresaId(uuid.uuid4()),
        ator_id=m.ids.UsuarioId(1),
        obra_id=m.ids_obras.ObraId(uuid.uuid4()),
        de=date(2026, 12, 1),
        ate=date(2026, 12, 31),
        diarios=20,
        fotos=40,
        com_logo=True,
    )
    assert evento.tipo == "relatorio.emitido" and evento.recurso == "obra"
    assert evento.dados() == {"de": "2026-12-01", "ate": "2026-12-31", "diarios": 20, "fotos": 40, "com_logo": 1}


@pytest.mark.parametrize(("plano", "selo"), [("free", True), ("pro", True), ("construtora", False)])
def test_selo_do_nivelo_sai_no_free_e_no_pro(m, plano, selo):
    assert m.planos.DIREITOS_DO_PLANO[m.planos.Plano(plano)].selo_do_nivelo_no_relatorio is selo
