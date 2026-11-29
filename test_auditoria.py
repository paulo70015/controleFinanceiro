"""
Testes unitários e de integração da trilha híbrida de auditoria (`audit_logs`).

Cobre:
- Criação idempotente da tabela `audit_logs`, `audit_contexto` e dos 48 triggers SQLite
- Captura de `dados_antes` / `dados_depois` e cálculo de `diff` em INSERT/UPDATE/DELETE
- Correlação causal (`correlation_id`) entre ação HTTP e efeitos colaterais automáticos
  (ex.: despesa com conta vinculada -> `depositos_conta`; status pago -> materialização de fixas)
- Preservação de logs após `DELETE /api/ano/<ano>` (sem FK cascade sobre `audit_logs`)
- Registro de leituras (`GET /api/dados/<ano>`, `GET /api/busca/<ano>`)
- Não recursão em `/api/logs` e `/api/logs/correlacao/<id>`
- Filtros e paginação na API `/api/logs`
- Repositório Supabase (unitário com cliente fake)
"""

import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest


_ORIG_SQLITE_DB_PATH = os.environ.get("SQLITE_DB_PATH")
_ORIG_DB_MODE = os.environ.get("DB_MODE")

# Força SQLite isolado em pasta temporária ANTES de importar app/factory
TMPDIR = tempfile.mkdtemp(prefix="test_auditoria_")
DB_PATH = Path(TMPDIR) / "financeiro_audit_test.db"

os.environ["DB_MODE"] = "sqlite"
os.environ["SQLITE_DB_PATH"] = str(DB_PATH)
os.environ.pop("SUPABASE_URL", None)
os.environ.pop("SUPABASE_KEY", None)

import financeiro.infrastructure.repository_factory as _rf
_rf._sqlite_initialized = False

from app import create_app
from financeiro.domain.auditoria.entities import (
    AuditLog,
    TABELAS_AUDITADAS,
    calcular_diff_campos,
    deve_auditar_rota,
)
from financeiro.infrastructure.sqlite.schema import init_db
from financeiro.infrastructure.supabase.auditoria_repository import SupabaseAuditoriaRepository


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DB_MODE", "sqlite")
    monkeypatch.setenv("SQLITE_DB_PATH", str(DB_PATH))
    _rf._sqlite_initialized = False
    if DB_PATH.exists():
        DB_PATH.unlink()
    flask_app = create_app()
    flask_app.config["TESTING"] = True
    with flask_app.test_client() as test_client:
        yield test_client


# Restaura SQLITE_DB_PATH imediatamente após imports do módulo para não contaminar
# outros módulos coletados na mesma sessão pytest (ex: test_db_backup.py).
if _ORIG_SQLITE_DB_PATH is None:
    os.environ.pop("SQLITE_DB_PATH", None)
else:
    os.environ["SQLITE_DB_PATH"] = _ORIG_SQLITE_DB_PATH


def _conn():
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA recursive_triggers = ON")
    return c


def test_regras_dominio_rotas_e_diff():
    assert deve_auditar_rota("/") is True
    assert deve_auditar_rota("/api/dados/2026") is True
    assert deve_auditar_rota("/api/despesa") is True
    assert deve_auditar_rota("/api/logs") is False
    assert deve_auditar_rota("/api/logs/correlacao/abc123") is False
    assert deve_auditar_rota("/static/css/app.css") is False
    assert deve_auditar_rota("/favicon.ico") is False

    diff = calcular_diff_campos(
        {"valor": 100.0, "nota": "antiga", "data_alteracao": "2026-01-01"},
        {"valor": 250.0, "nota": "antiga", "data_alteracao": "2026-01-02"},
    )
    assert diff == [{"campo": "valor", "antes": 100.0, "depois": 250.0}]


def test_schema_cria_todos_triggers_idempotente(client):
    # Garante inicialização e reexecução idempotente
    init_db(_conn)
    c = _conn()
    triggers = {
        r[0]
        for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'trg_audit_%'"
        ).fetchall()
    }
    # Chaves internas de config não devem gerar log durante init_db
    logs_boot = c.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
    c.close()

    assert len(triggers) == len(TABELAS_AUDITADAS) * 3
    assert logs_boot == 0


def test_despesa_com_conta_vinculada_gera_cadeia_correlacionada(client):
    ano = 2036
    assert client.post("/api/ano", json={"ano": ano}).status_code == 200
    assert client.post("/api/conta", json={"nome": "NuTeste", "saldo_inicial": 1000}).status_code == 200

    c = _conn()
    conta_id = c.execute("SELECT id FROM contas_correntes WHERE nome='NuTeste'").fetchone()["id"]
    c.close()

    assert client.post(
        "/api/categoria",
        json={"ano": ano, "nome": "Mercado", "conta_vinculada_id": conta_id},
    ).status_code == 200

    res = client.post(
        "/api/despesa",
        json={"ano": ano, "mes": 4, "categoria": "Mercado", "valor": 150.5, "nota": "Feira"},
    )
    assert res.status_code == 200
    despesa_id = res.get_json()["id"]

    # Busca logs da tabela despesas (trigger INSERT)
    logs_res = client.get(f"/api/logs?ano={ano}&mes=4&tabela=despesas&operacao=INSERT").get_json()
    assert logs_res["total"] >= 1
    item_desp = logs_res["itens"][0]
    assert item_desp["origem"] == "trigger"
    assert item_desp["registro_id"] == str(despesa_id)
    assert item_desp["dados_antes"] is None
    assert item_desp["dados_depois"]["valor"] == 150.5
    corr_id = item_desp["correlation_id"]
    assert corr_id

    # Verifica toda a cadeia causal ligada ao mesmo correlation_id
    cadeia = client.get(f"/api/logs/correlacao/{corr_id}").get_json()["itens"]
    tabelas_origens = [(x["origem"], x["operacao"], x["tabela"]) for x in cadeia]
    assert ("trigger", "INSERT", "despesas") in tabelas_origens
    assert ("trigger", "INSERT", "depositos_conta") in tabelas_origens
    assert ("http", "ACAO", "despesas") in tabelas_origens

    # Editar despesa e conferir diff antes/depois
    assert client.put(
        f"/api/despesa/{despesa_id}",
        json={"valor": 200.0, "nota": "Feira atualizada"},
    ).status_code == 200

    upd_res = client.get(f"/api/logs?tabela=despesas&operacao=UPDATE").get_json()
    assert upd_res["total"] >= 1
    upd = upd_res["itens"][0]
    assert upd["dados_antes"]["valor"] == 150.5
    assert upd["dados_depois"]["valor"] == 200.0
    campos_diff = {d["campo"]: (d["antes"], d["depois"]) for d in upd["diff"]}
    assert campos_diff["valor"] == (150.5, 200.0)
    assert campos_diff["nota"] == ("Feira", "Feira atualizada")


def test_leituras_sao_logadas_e_consulta_logs_nao_gera_recursao(client):
    ano = 2037
    client.post("/api/ano", json={"ano": ano})

    res_dados = client.get(f"/api/dados/{ano}")
    assert res_dados.status_code == 200
    res_busca = client.get(f"/api/busca/{ano}?q=mercado")
    assert res_busca.status_code == 200

    # Leituras devem estar gravadas
    leituras = client.get(f"/api/logs?ano={ano}&operacao=LEITURA").get_json()
    rotas_logadas = [item["rota"] for item in leituras["itens"]]
    assert f"/api/dados/{ano}" in rotas_logadas
    assert f"/api/busca/{ano}" in rotas_logadas

    # Chamar /api/logs repetidas vezes NÃO pode criar novos registros
    total_antes = client.get("/api/logs?limite=1").get_json()["total"]
    _ = client.get("/api/logs?limite=20")
    _ = client.get("/api/logs?operacao=LEITURA")
    total_depois = client.get("/api/logs?limite=1").get_json()["total"]
    assert total_depois == total_antes


def test_excluir_ano_preserva_logs_e_registra_cascade(client):
    ano = 2038
    client.post("/api/ano", json={"ano": ano})
    client.post("/api/categoria", json={"ano": ano, "nome": "Lazer"})
    client.post("/api/despesa", json={"ano": ano, "mes": 2, "categoria": "Lazer", "valor": 80.0, "nota": "Cinema"})

    res_del = client.delete(f"/api/ano/{ano}")
    assert res_del.status_code == 200

    # Logs do ano excluído devem continuar existindo em audit_logs!
    logs_del = client.get(f"/api/logs?ano={ano}&operacao=DELETE").get_json()
    tabelas_deletadas = {item["tabela"] for item in logs_del["itens"]}
    assert "anos" in tabelas_deletadas
    assert "despesas" in tabelas_deletadas
    assert "categorias" in tabelas_deletadas


def test_pagamento_status_materializa_fixas_na_mesma_cadeia(client):
    ano = 2039
    assert client.post("/api/ano", json={"ano": ano}).status_code == 200
    assert client.post("/api/conta", json={"nome": "ContaFixa", "saldo_inicial": 500}).status_code == 200
    c = _conn()
    conta_id = c.execute("SELECT id FROM contas_correntes WHERE nome='ContaFixa'").fetchone()["id"]
    c.close()

    assert client.post(
        "/api/categoria",
        json={"ano": ano, "nome": "CartaoAudit", "inclui_fixas": 1, "conta_vinculada_id": conta_id},
    ).status_code == 200
    c = _conn()
    cat_id = c.execute("SELECT id FROM categorias WHERE nome='CartaoAudit' AND ano=?", (ano,)).fetchone()["id"]
    c.close()

    assert client.post(
        "/api/fixa",
        json={"ano": ano, "descricao": "Internet", "valor": 120.0, "dia": 10, "cat_id": cat_id},
    ).status_code == 200

    # Marcar mês futuro como PAGO (status=2) -> materializa Soma das Despesas Fixas + débito na conta + exceção
    res = client.post(
        "/api/pagamento_status",
        json={"ano": ano, "mes": 11, "categoria": "CartaoAudit", "status": 2},
    )
    assert res.status_code == 200

    st_logs = client.get(f"/api/logs?ano={ano}&mes=11&tabela=pagamento_status&operacao=INSERT").get_json()
    assert st_logs["total"] >= 1
    corr_id = st_logs["itens"][0]["correlation_id"]
    assert corr_id

    cadeia = client.get(f"/api/logs/correlacao/{corr_id}").get_json()["itens"]
    triplas = {(x["origem"], x["operacao"], x["tabela"]) for x in cadeia}
    assert ("trigger", "INSERT", "pagamento_status") in triplas
    assert ("trigger", "INSERT", "despesas") in triplas
    assert ("trigger", "INSERT", "depositos_conta") in triplas
    assert ("trigger", "INSERT", "fixas_excecoes") in triplas
    assert ("http", "ACAO", "pagamento_status") in triplas


def test_rendimento_com_conta_vinculada_reflete_na_mesma_cadeia(client):
    ano = 2040
    assert client.post("/api/ano", json={"ano": ano}).status_code == 200
    assert client.post("/api/conta", json={"nome": "ContaRend", "saldo_inicial": 0}).status_code == 200
    c = _conn()
    conta_id = c.execute("SELECT id FROM contas_correntes WHERE nome='ContaRend'").fetchone()["id"]
    c.close()

    res_local = client.post(
        "/api/rendimento/local",
        json={"ano": ano, "nome": "CDB Audit", "conta_vinculada_id": conta_id},
    )
    assert res_local.status_code == 200
    local_id = res_local.get_json()["id"]

    res_lanc = client.post(
        "/api/rendimento/lancamento",
        json={"ano": ano, "mes": 6, "local_id": local_id, "tipo": "aporte", "valor": 1000.0, "nota": "Aporte"},
    )
    assert res_lanc.status_code == 200

    logs_r = client.get(f"/api/logs?ano={ano}&mes=6&tabela=rendimentos_lancamentos&operacao=INSERT").get_json()
    assert logs_r["total"] >= 1
    corr_id = logs_r["itens"][0]["correlation_id"]
    cadeia = client.get(f"/api/logs/correlacao/{corr_id}").get_json()["itens"]
    triplas = {(x["origem"], x["operacao"], x["tabela"]) for x in cadeia}
    assert ("trigger", "INSERT", "rendimentos_lancamentos") in triplas
    assert ("trigger", "INSERT", "movimentacoes_mensais") in triplas
    assert ("http", "ACAO", "rendimentos_lancamentos") in triplas

    # Saque reflete como débito negativo; ignorar_reflexo=True não gera movimentação
    res_saque = client.post(
        "/api/rendimento/lancamento",
        json={"ano": ano, "mes": 7, "local_id": local_id, "tipo": "saque", "valor": 400.0, "nota": ""},
    )
    assert res_saque.status_code == 200
    saque_id = res_saque.get_json()["id"]

    res_ign = client.post(
        "/api/rendimento/lancamento",
        json={
            "ano": ano, "mes": 7, "local_id": local_id,
            "tipo": "saque", "valor": 200.0, "nota": "", "ignorar_reflexo": True,
        },
    )
    assert res_ign.status_code == 200
    ign_id = res_ign.get_json()["id"]

    c = _conn()
    mov_saque = c.execute(
        "SELECT tipo, valor FROM movimentacoes_mensais WHERE rendimento_lancamento_id = ?",
        (saque_id,),
    ).fetchone()
    mov_ign = c.execute(
        "SELECT id FROM movimentacoes_mensais WHERE rendimento_lancamento_id = ?",
        (ign_id,),
    ).fetchone()
    c.close()

    assert mov_saque["tipo"] == "saque"
    assert mov_saque["valor"] == -400.0
    assert mov_ign is None


def test_supabase_auditoria_repository_contrato():
    chamadas = []

    class _FakeTable:
        def __init__(self, nome):
            self.nome = nome

        def insert(self, payload):
            chamadas.append(("insert", self.nome, payload))
            return self

        def select(self, cols, count=None):
            chamadas.append(("select", self.nome, cols, count))
            return self

        def eq(self, col, val):
            chamadas.append(("eq", col, val))
            return self

        def gte(self, col, val):
            return self

        def lte(self, col, val):
            return self

        def or_(self, expr):
            chamadas.append(("or", expr))
            return self

        def order(self, col, desc=False):
            return self

        def range(self, start, end):
            return self

        def execute(self):
            return SimpleNamespace(data=[{"id": 99, "operacao": "INSERT"}], count=1)

    class _FakeClient:
        def table(self, nome):
            return _FakeTable(nome)

    repo = SupabaseAuditoriaRepository(lambda: _FakeClient())
    novo_id = repo.registrar(
        AuditLog(operacao="ACAO", tabela="despesas", resumo="Teste Supabase", dados_depois={"valor": 10})
    )
    assert novo_id == 99

    res = repo.listar({"ano": 2026, "busca": "teste,injecao()", "limite": 10, "offset": 0})
    assert res["total"] == 1
    assert len(res["itens"]) == 1
    # Verifica sanitização de caracteres reservados do PostgREST `.or_()`
    or_calls = [c[1] for c in chamadas if c[0] == "or"]
    assert or_calls and "()" not in or_calls[0]


def teardown_module():
    _rf._sqlite_initialized = False
    if _ORIG_SQLITE_DB_PATH is None:
        os.environ.pop("SQLITE_DB_PATH", None)
    else:
        os.environ["SQLITE_DB_PATH"] = _ORIG_SQLITE_DB_PATH
    if _ORIG_DB_MODE is not None:
        os.environ["DB_MODE"] = _ORIG_DB_MODE
    shutil.rmtree(TMPDIR, ignore_errors=True)
