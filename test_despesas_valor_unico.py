"""
Testes unitários e de integração da regra de valor único vs múltiplos lançamentos
por categoria (`is_cartao` / `permite_multiplos`).
"""

import sqlite3
import tempfile
from pathlib import Path

from financeiro.application.categorias.use_cases import CategoriasUseCases
from financeiro.application.despesas.use_cases import DespesasUseCases
from financeiro.infrastructure.sqlite.admin_repository import SQLiteAdminRepository
from financeiro.infrastructure.sqlite.categorias_repository import SQLiteCategoriasRepository
from financeiro.infrastructure.sqlite.contas_repository import SQLiteContasRepository
from financeiro.infrastructure.sqlite.dashboard_repository import SQLiteDashboardRepository
from financeiro.infrastructure.sqlite.despesas_repository import SQLiteDespesasRepository
from financeiro.infrastructure.sqlite.schema import init_db


def _make_db():
    tmpdir = tempfile.mkdtemp(prefix="test_valor_unico_")
    db_path = Path(tmpdir) / "financeiro.db"

    def factory(**_kwargs):
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    init_db(factory)
    return factory


def test_categoria_simples_faz_upsert_em_lancar_e_lancar_lote():
    factory = _make_db()
    cat_repo = SQLiteCategoriasRepository(factory)
    desp_repo = SQLiteDespesasRepository(factory)
    contas_repo = SQLiteContasRepository(factory)
    cat_uc = CategoriasUseCases(cat_repo)
    desp_uc = DespesasUseCases(desp_repo, cat_repo)

    conn = factory()
    conn.execute("INSERT INTO anos(ano) VALUES (2026)")
    conn.execute("INSERT INTO contas_correntes(nome, ordem, saldo_inicial) VALUES ('NuConta', 1, 0)")
    conta_id = conn.execute("SELECT id FROM contas_correntes WHERE nome='NuConta'").fetchone()["id"]
    conn.commit()
    conn.close()

    cat_uc.criar({
        "ano": 2026,
        "nome": "Condomínio",
        "is_cartao": 0,
        "permite_multiplos": 0,
        "conta_vinculada_id": conta_id,
    })

    id1 = desp_uc.lancar({"ano": 2026, "mes": 9, "categoria": "Condomínio", "valor": 1000.0, "nota": "dia 2"})
    id2 = desp_uc.lancar({"ano": 2026, "mes": 9, "categoria": "Condomínio", "valor": 1223.34, "nota": "dia 2 atualizado"})

    assert id2 == id1
    det = desp_uc.detalhar(2026, 9, "Condomínio")
    assert len(det) == 1
    assert det[0]["valor"] == 1223.34
    assert det[0]["nota"] == "dia 2 atualizado"

    # Depósito vinculado também deve refletir apenas o valor atualizado (sem duplicar)
    conn = factory()
    deps = conn.execute("SELECT valor, nota FROM depositos_conta WHERE despesa_id=?", (id1,)).fetchall()
    conn.close()
    assert len(deps) == 1
    assert deps[0]["valor"] == -1223.34

    # Lote deve atualizar mês 9 (upsert) e inserir os demais meses (sem duplicar mês 9)
    ids_lote = desp_uc.lancar_lote({
        "ano": 2026,
        "categoria": "Condomínio",
        "valor": 1300.0,
        "acrescimo": 0,
        "nota": "reajuste",
        "meses": [9, 10],
    })
    assert ids_lote[0] == id1
    assert len(desp_uc.detalhar(2026, 9, "Condomínio")) == 1
    assert desp_uc.detalhar(2026, 9, "Condomínio")[0]["valor"] == 1300.0
    assert len(desp_uc.detalhar(2026, 10, "Condomínio")) == 1
    assert desp_uc.detalhar(2026, 10, "Condomínio")[0]["valor"] == 1300.0


def test_categoria_cartao_e_outros_aceitam_multiplos_lancamentos():
    factory = _make_db()
    cat_repo = SQLiteCategoriasRepository(factory)
    desp_repo = SQLiteDespesasRepository(factory)
    cat_uc = CategoriasUseCases(cat_repo)
    desp_uc = DespesasUseCases(desp_repo, cat_repo)

    cat_uc.criar({"ano": 2026, "nome": "Cartão [NU]", "is_cartao": 1})
    cat_uc.criar({"ano": 2026, "nome": "Outros", "is_cartao": 0, "permite_multiplos": 1})

    c1 = desp_uc.lancar({"ano": 2026, "mes": 4, "categoria": "Cartão [NU]", "valor": 100.0, "nota": "Item 1"})
    c2 = desp_uc.lancar({"ano": 2026, "mes": 4, "categoria": "Cartão [NU]", "valor": 200.0, "nota": "Item 2"})
    assert c1 != c2
    assert len(desp_uc.detalhar(2026, 4, "Cartão [NU]")) == 2

    o1 = desp_uc.lancar({"ano": 2026, "mes": 4, "categoria": "Outros", "valor": 1000.0, "nota": "Auxílio"})
    o2 = desp_uc.lancar({"ano": 2026, "mes": 4, "categoria": "Outros", "valor": 3000.0, "nota": "Devolução"})
    assert o1 != o2
    assert len(desp_uc.detalhar(2026, 4, "Outros")) == 2


def test_dashboard_e_duplicar_ano_preservam_permite_multiplos():
    factory = _make_db()
    cat_repo = SQLiteCategoriasRepository(factory)
    cat_uc = CategoriasUseCases(cat_repo)
    admin_repo = SQLiteAdminRepository(factory)
    dash_repo = SQLiteDashboardRepository(factory, ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"])

    cat_uc.criar({"ano": 2026, "nome": "Condomínio", "is_cartao": 0, "permite_multiplos": 0})
    cat_uc.criar({"ano": 2026, "nome": "Outros", "is_cartao": 0, "permite_multiplos": 1})
    cat_uc.criar({"ano": 2026, "nome": "Cartão", "is_cartao": 1})

    admin_repo.duplicate_year(2026, 2027)
    dados_2027 = dash_repo.get_dados_ano(2027)
    por_nome = {c["nome"]: c for c in dados_2027["categorias"]}

    assert por_nome["Condomínio"]["permite_multiplos"] == 0
    assert por_nome["Outros"]["permite_multiplos"] == 1
    assert por_nome["Cartão"]["is_cartao"] == 1
    assert por_nome["Cartão"]["permite_multiplos"] == 1


def test_migracao_sqlite_ativa_permite_multiplos_para_cartao_e_outros():
    tmpdir = tempfile.mkdtemp(prefix="test_mig_mult_")
    db_path = Path(tmpdir) / "financeiro.db"

    def factory(**_kwargs):
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    init_db(factory)
    # Simula banco anterior sem coluna permite_multiplos
    conn = factory()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DROP TABLE categorias")
    conn.execute("""
        CREATE TABLE categorias(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            ordem INTEGER DEFAULT 0,
            inclui_fixas INTEGER DEFAULT 0,
            conta_vinculada_id INTEGER DEFAULT NULL,
            tooltip TEXT,
            ano INTEGER NOT NULL,
            is_cartao INTEGER DEFAULT 0,
            FOREIGN KEY(ano) REFERENCES anos(ano) ON DELETE CASCADE
        )
    """)
    conn.execute("INSERT OR IGNORE INTO anos(ano) VALUES (2026)")
    conn.execute("INSERT INTO categorias(nome, ordem, ano, is_cartao) VALUES ('Condomínio', 1, 2026, 0)")
    conn.execute("INSERT INTO categorias(nome, ordem, ano, is_cartao) VALUES ('Outros', 2, 2026, 0)")
    conn.execute("INSERT INTO categorias(nome, ordem, ano, is_cartao) VALUES ('Cartão [NU]', 3, 2026, 1)")
    conn.commit()
    conn.close()

    # Re-executa init_db para disparar migração
    init_db(factory)

    conn = factory()
    rows = {r["nome"]: r["permite_multiplos"] for r in conn.execute("SELECT nome, permite_multiplos FROM categorias").fetchall()}
    conn.close()

    assert rows["Condomínio"] == 0
    assert rows["Outros"] == 1
    assert rows["Cartão [NU]"] == 1
