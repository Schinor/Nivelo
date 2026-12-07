"""Regras da exportação e da exclusão da empresa (ADR 019), sem banco."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

AGORA = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
EMPRESA = uuid.UUID("0190f3a0-0000-7000-8000-00000000000a")


@pytest.fixture
def d(api):
    from app.privacidade.domain import exclusao, exportacao
    from app.shared.domain.ids import EmpresaId, UsuarioId

    class D:
        pass

    d = D()
    d.exp, d.exc = exportacao, exclusao
    d.empresa, d.dono = EmpresaId(EMPRESA), UsuarioId(1)
    return d


def test_exportacao_nasce_pendente_com_evento_so_de_ids(d):
    e = d.exp.Exportacao.pedir(d.empresa, d.dono, AGORA, ja_pendente=False)

    assert e.status is d.exp.StatusDaExportacao.PENDENTE
    [evento] = e.eventos
    assert evento.tipo == "exportacao.pedida" and evento.dados() == {} and evento.recurso_id == str(e.id)


def test_segunda_exportacao_pendente_e_conflito(d):
    with pytest.raises(d.exp.ExportacaoEmAndamento) as erro:
        d.exp.Exportacao.pedir(d.empresa, d.dono, AGORA, ja_pendente=True)
    assert erro.value.status == 409


def test_exportacao_pronta_vale_24_horas(d):
    e = d.exp.Exportacao.pedir(d.empresa, d.dono, AGORA, ja_pendente=False)
    chave = d.exp.Exportacao.chave_no_bucket(d.empresa, e.id)

    e.concluir(chave, 1234, 7, AGORA)

    assert chave == f"exportacoes/{EMPRESA}/{e.id}.zip"
    assert e.exigir_disponivel(AGORA + timedelta(hours=23, minutes=59)) == chave
    with pytest.raises(d.exp.ExportacaoIndisponivel):
        e.exigir_disponivel(AGORA + timedelta(hours=24))
    assert e.eventos[-1].dados() == {"tamanho_bytes": 1234, "arquivos": 7}


def test_exportacao_pendente_nao_se_baixa_e_nao_conclui_duas_vezes(d):
    e = d.exp.Exportacao.pedir(d.empresa, d.dono, AGORA, ja_pendente=False)
    with pytest.raises(d.exp.ExportacaoIndisponivel):
        e.exigir_disponivel(AGORA)
    e.concluir("k", 1, 1, AGORA)
    with pytest.raises(ValueError):
        e.concluir("k", 1, 1, AGORA)


def test_expirar_devolve_a_chave_e_some_com_ela(d):
    e = d.exp.Exportacao.pedir(d.empresa, d.dono, AGORA, ja_pendente=False)
    e.concluir("k", 1, 1, AGORA)

    assert e.expirar() == "k"
    assert e.object_key is None and e.status is d.exp.StatusDaExportacao.EXPIRADA


@pytest.mark.parametrize("digitado", ["Construtora Horizonte", "  construtora   HORIZONTE "])
def test_exclusao_agenda_para_30_dias_com_o_nome_certo(d, digitado):
    x = d.exc.ExclusaoDaEmpresa.agendar(d.empresa, d.dono, digitado, "Construtora Horizonte", AGORA, False)

    assert x.agendada_para == AGORA + timedelta(days=30)
    [evento] = x.eventos
    assert evento.tipo == "empresa.exclusao_agendada" and evento.dados() == {"agendada_para": "2027-01-03"}


@pytest.mark.parametrize("digitado", ["", "   ", "Construtora", "Construtora Horizonte Ltda"])
def test_exclusao_com_o_nome_errado_e_recusada(d, digitado):
    with pytest.raises(d.exc.NomeDaEmpresaNaoConfere) as erro:
        d.exc.ExclusaoDaEmpresa.agendar(d.empresa, d.dono, digitado, "Construtora Horizonte", AGORA, False)
    assert erro.value.status == 422


def test_exclusao_ja_agendada_e_conflito_antes_de_olhar_o_nome(d):
    with pytest.raises(d.exc.ExclusaoJaAgendada):
        d.exc.ExclusaoDaEmpresa.agendar(d.empresa, d.dono, "qualquer", "", AGORA, True)


def test_exclusao_so_executa_na_data_e_o_ator_e_quem_pediu(d):
    x = d.exc.ExclusaoDaEmpresa.agendar(d.empresa, d.dono, "X", "X", AGORA, False)

    assert not x.vencida(AGORA + timedelta(days=29, hours=23))
    with pytest.raises(ValueError):
        x.executar(AGORA + timedelta(days=29))
    x.executar(AGORA + timedelta(days=30))

    assert x.eventos[-1].tipo == "empresa.excluida" and x.eventos[-1].ator_id == d.dono


def test_desistir_gera_o_evento(d):
    from app.shared.domain.ids import UsuarioId

    x = d.exc.ExclusaoDaEmpresa.agendar(d.empresa, d.dono, "X", "X", AGORA, False)
    x.cancelar(UsuarioId(9))

    assert x.eventos[-1].tipo == "empresa.exclusao_cancelada" and x.eventos[-1].ator_id == UsuarioId(9)
