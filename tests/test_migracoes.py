"""Migrações do Alembic dos dois serviços, num SQLite temporário (o PostgreSQL roda no CI).

O Alembic roda em subprocesso, porque a API e o auth-service têm, cada um, um pacote `app`.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PASTAS = {"auth": RAIZ / "auth-service", "api": RAIZ / "backend"}


def alembic(servico: str, banco: Path, *args: str) -> str:
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{banco}", "SECRET_KEY": "teste"}
    resultado = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=PASTAS[servico],
        env=env,
        capture_output=True,
        text=True,
    )
    assert resultado.returncode == 0, resultado.stderr[-2000:]
    return resultado.stderr + resultado.stdout


def conectar(banco: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(banco)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def tabelas(banco: Path) -> set[str]:
    with conectar(banco) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


@pytest.fixture
def banco(tmp_path: Path) -> Path:
    return tmp_path / "nivelo.db"


# ── Identidade (auth-service) ────────────────────────────────────────────────

TABELAS_DA_IDENTIDADE = {"usuarios", "empresas", "vinculos", "convites", "reset_tokens"}


def test_baseline_da_identidade_cria_as_tabelas_sem_o_rbac_antigo(banco):
    alembic("auth", banco, "upgrade", "head")

    assert TABELAS_DA_IDENTIDADE <= tabelas(banco)
    with conectar(banco) as conn:
        colunas = {r[1] for r in conn.execute("PRAGMA table_info(usuarios)")}
    assert "admin_plataforma" in colunas
    assert not {"role", "role_id", "premium"} & colunas
    assert not {"roles", "permissions", "stripe_eventos_processados"} & tabelas(banco)


def test_baseline_da_identidade_desce_e_sobe_de_novo(banco):
    alembic("auth", banco, "upgrade", "head")
    assert "Running upgrade" not in alembic("auth", banco, "upgrade", "head")
    alembic("auth", banco, "downgrade", "base")
    assert not TABELAS_DA_IDENTIDADE & tabelas(banco)
    alembic("auth", banco, "upgrade", "head")
    assert TABELAS_DA_IDENTIDADE <= tabelas(banco)


def test_consentimento_de_marketing_nasce_recusado_e_desce(banco):
    alembic("auth", banco, "upgrade", "head")

    def colunas():
        with conectar(banco) as conn:
            return {r[1] for r in conn.execute("PRAGMA table_info(usuarios)")}

    assert {"aceita_marketing", "consentimento_em", "consentimento_versao"} <= colunas()
    with conectar(banco) as conn:
        conn.execute("INSERT INTO usuarios (nome, email, senha_hash) VALUES ('Ana', 'ana@x.com', 'h')")
        assert conn.execute("SELECT aceita_marketing FROM usuarios").fetchone()[0] == 0
    alembic("auth", banco, "downgrade", "0001_baseline_postgres")
    assert not {"aceita_marketing", "consentimento_em", "consentimento_versao"} & colunas()
    alembic("auth", banco, "upgrade", "head")


def test_email_e_unico_sem_distinguir_maiusculas(banco):
    alembic("auth", banco, "upgrade", "head")
    with conectar(banco) as conn:
        conn.execute("INSERT INTO usuarios (nome, email, senha_hash) VALUES ('Ana', 'ana@x.com', 'h')")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO usuarios (nome, email, senha_hash) VALUES ('Ana 2', 'Ana@X.com', 'h')")


def test_vinculo_exige_usuario_e_empresa_existentes_e_papel_valido(banco):
    alembic("auth", banco, "upgrade", "head")
    empresa = "0190f3a0-0000-7000-8000-000000000001"
    with conectar(banco) as conn:
        conn.execute("INSERT INTO usuarios (nome, email, senha_hash) VALUES ('Ana', 'a@x.com', 'h')")
        conn.execute("INSERT INTO empresas (id, nome, tipo_pessoa) VALUES (?, 'Rocha Reformas', 'PJ')", (empresa,))
        conn.execute("INSERT INTO vinculos (usuario_id, empresa_id, papel) VALUES (1, ?, 'dono')", (empresa,))

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO vinculos (usuario_id, empresa_id, papel) VALUES (1, ?, 'dono')", (empresa,)
            )  # mesmo usuário na mesma empresa duas vezes
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO vinculos (usuario_id, empresa_id, papel) VALUES (99, ?, 'cliente')", (empresa,)
            )  # usuário inexistente


def test_documento_da_empresa_e_opcional_e_unico_quando_informado(banco):
    alembic("auth", banco, "upgrade", "head")
    with conectar(banco) as conn:
        conn.execute("INSERT INTO empresas (id, nome, tipo_pessoa) VALUES ('a', 'Autônomo 1', 'PF')")
        conn.execute("INSERT INTO empresas (id, nome, tipo_pessoa) VALUES ('b', 'Autônomo 2', 'PF')")
        conn.execute(
            "INSERT INTO empresas (id, nome, tipo_pessoa, documento) VALUES ('c', 'Construtora', 'PJ', '12345678000190')"
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO empresas (id, nome, tipo_pessoa, documento) VALUES ('d', 'Cópia', 'PJ', '12345678000190')"
            )


# ── Domínio (API) ────────────────────────────────────────────────────────────

EMPRESA_A = "0190f3a0-0000-7000-8000-00000000000a"
EMPRESA_B = "0190f3a0-0000-7000-8000-00000000000b"
OBRA_A = "0190f3a0-0000-7000-8000-0000000000a1"
DIARIO_A = "0190f3a0-0000-7000-8000-0000000000d1"

TABELAS_DO_DOMINIO = {
    "obras",
    "obra_membros",
    "diarios",
    "ocorrencias",
    "diario_fotos",
    "diario_revisoes",
    "comentarios",
    "assinaturas",
    "stripe_eventos",
    "outbox",
    "logos_de_empresa",
    "exportacoes",
    "exclusoes_de_empresa",
}


def _obra(conn, obra_id=OBRA_A, empresa=EMPRESA_A, inicio="2026-10-01", termino="2026-12-20"):
    conn.execute(
        "INSERT INTO obras (id, empresa_id, nome, logradouro, cidade, uf, cliente_nome, data_inicio,"
        " previsao_termino, criado_por) VALUES (?, ?, 'Casa da Rua 7', 'Rua 7, 100', 'Marília', 'SP',"
        " 'Sr. Jorge', ?, ?, 1)",
        (obra_id, empresa, inicio, termino),
    )


def _diario(conn, diario_id=DIARIO_A, empresa=EMPRESA_A, obra=OBRA_A, data="2026-11-02"):
    conn.execute(
        "INSERT INTO diarios (id, empresa_id, obra_id, data, autor_id) VALUES (?, ?, ?, ?, 1)",
        (diario_id, empresa, obra, data),
    )


@pytest.fixture
def dominio(banco):
    alembic("api", banco, "upgrade", "head")
    return banco


def test_dominio_cria_as_tabelas_com_empresa_id(dominio):
    assert TABELAS_DO_DOMINIO <= tabelas(dominio)
    with conectar(dominio) as conn:
        for tabela in TABELAS_DO_DOMINIO - {"stripe_eventos", "outbox"}:
            colunas = {r[1] for r in conn.execute(f"PRAGMA table_info({tabela})")}
            assert "empresa_id" in colunas, tabela


def test_dominio_tem_tres_ou_mais_tabelas_com_chave_estrangeira(dominio):
    with conectar(dominio) as conn:
        com_fk = {t for t in TABELAS_DO_DOMINIO if conn.execute(f"PRAGMA foreign_key_list({t})").fetchall()}
    assert {"obra_membros", "diarios", "ocorrencias", "diario_fotos", "diario_revisoes", "comentarios"} <= com_fk


# As constraints (FK composta, únicos, CHECKs, cascatas) estão em test_constraints_dominio.py,
# que roda no SQLite e no PostgreSQL.


def test_baseline_do_dominio_tem_backoff_da_outbox_e_foto_apos_publicacao(dominio):
    def colunas(tabela):
        with conectar(dominio) as conn:
            return {r[1] for r in conn.execute(f"PRAGMA table_info({tabela})")}

    assert {"proxima_tentativa_em", "ultimo_erro"} <= colunas("outbox")
    assert "apos_publicacao" in colunas("diario_fotos")


def test_baseline_do_dominio_desce_e_sobe_de_novo(dominio):
    alembic("api", dominio, "downgrade", "base")
    assert not (TABELAS_DO_DOMINIO | {"perfis"}) & tabelas(dominio)
    alembic("api", dominio, "upgrade", "head")
    assert TABELAS_DO_DOMINIO | {"perfis"} <= tabelas(dominio)
    assert "Running upgrade" not in alembic("api", dominio, "upgrade", "head")


def test_logos_de_empresa_descem_sem_levar_a_baseline(dominio):
    alembic("api", dominio, "downgrade", "0001_baseline_postgres")
    assert not {"logos_de_empresa", "exportacoes", "exclusoes_de_empresa"} & tabelas(dominio)
    assert TABELAS_DO_DOMINIO - {"logos_de_empresa", "exportacoes", "exclusoes_de_empresa"} <= tabelas(dominio)
    alembic("api", dominio, "upgrade", "head")
    assert "logos_de_empresa" in tabelas(dominio)


def test_privacidade_desce_sem_levar_os_logos_e_so_aceita_uma_exportacao_pendente(dominio):
    alembic("api", dominio, "downgrade", "-1")
    assert not {"exportacoes", "exclusoes_de_empresa"} & tabelas(dominio)
    assert "logos_de_empresa" in tabelas(dominio)
    alembic("api", dominio, "upgrade", "head")

    with conectar(dominio) as conn:
        inserir = (
            "INSERT INTO exportacoes (id, empresa_id, status, pedida_por, pedida_em) VALUES (?, ?, ?, 1, '2026-12-04')"
        )
        conn.execute(inserir, ("0190f3a0-0000-7000-8000-0000000000e1", EMPRESA_A, "pendente"))
        conn.execute(inserir, ("0190f3a0-0000-7000-8000-0000000000e2", EMPRESA_A, "pronta"))
        conn.execute(inserir, ("0190f3a0-0000-7000-8000-0000000000e3", EMPRESA_B, "pendente"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(inserir, ("0190f3a0-0000-7000-8000-0000000000e4", EMPRESA_A, "pendente"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(inserir, ("0190f3a0-0000-7000-8000-0000000000e5", EMPRESA_A, "sumiu"))
