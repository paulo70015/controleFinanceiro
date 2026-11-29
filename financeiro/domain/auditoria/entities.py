"""
Entidades e regras puras de domínio para Auditoria / Logs do sistema.

Sem dependência de Flask, SQLite ou Supabase (DDD estrito).
Centraliza (DRY):
- Lista canônica das tabelas auditadas e suas colunas (`TABELAS_AUDITADAS`)
- Regras de filtragem de rotas (`deve_auditar_rota`)
- Descrição semântica em PT-BR das ações HTTP (`descrever_acao_http`)
- Cálculo de diff campo-a-campo (`calcular_diff_campos`)
- Sanitização de payloads (`sanitizar_payload`)
"""

from dataclasses import dataclass
import re
from typing import Any


# Versão da geração de triggers SQLite — incrementar ao alterar colunas auditadas
AUDIT_TRIGGERS_VERSION = "3"

# Chaves internas da tabela `config` ignoradas nos triggers de auditoria
CONFIG_CHAVES_INTERNAS = ("schema_version", "audit_triggers_version")

# Fonte única da verdade (DRY) para geração de triggers SQLite, filtros e documentação.
# Formato: (tabela, pk_col, ano_col, mes_col, colunas)
TABELAS_AUDITADAS: tuple[tuple[str, str, str | None, str | None, tuple[str, ...]], ...] = (
    ("anos", "ano", "ano", None, ("ano",)),
    ("config", "chave", None, None, ("chave", "valor")),
    ("contas_correntes", "id", None, None, ("id", "nome", "ordem", "saldo_inicial")),
    (
        "categorias",
        "id",
        "ano",
        None,
        ("id", "nome", "ordem", "inclui_fixas", "conta_vinculada_id", "tooltip", "ano", "is_cartao", "permite_multiplos"),
    ),
    (
        "despesas",
        "id",
        "ano",
        "mes",
        ("id", "ano", "mes", "categoria", "valor", "nota", "ignorar_total"),
    ),
    (
        "receitas",
        "id",
        "ano",
        "mes",
        ("id", "ano", "mes", "descricao", "valor", "nota", "status"),
    ),
    (
        "despesas_fixas_cartao",
        "id",
        "ano",
        None,
        ("id", "descricao", "valor", "dia", "ativa", "cat_id", "ano"),
    ),
    ("fixas_excecoes", "id", "ano", "mes", ("id", "ano", "mes", "cat_id")),
    ("fixas_aplicadas_manual", "id", "ano", "mes", ("id", "ano", "mes", "fixa_id")),
    ("pagamento_status", "id", "ano", "mes", ("id", "ano", "mes", "categoria", "status")),
    ("rendimentos_realizados", "id", "ano", "mes", ("id", "ano", "mes", "status")),
    (
        "metas",
        "id",
        "ano_criacao",
        None,
        ("id", "descricao", "valor", "ano_meta", "concluida", "ano_criacao"),
    ),
    (
        "depositos_conta",
        "id",
        "ano",
        "mes",
        ("id", "ano", "mes", "conta_id", "valor", "nota", "despesa_id"),
    ),
    (
        "movimentacoes_mensais",
        "id",
        "ano",
        "mes",
        ("id", "ano", "mes", "conta_id", "valor", "nota", "tipo", "rendimento_lancamento_id"),
    ),
    (
        "rendimentos_locais",
        "id",
        "ano",
        None,
        ("id", "ano", "nome", "ordem", "projecao_taxa", "conta_vinculada_id"),
    ),
    (
        "rendimentos_lancamentos",
        "id",
        "ano",
        "mes",
        ("id", "ano", "mes", "local_id", "tipo", "valor", "nota", "ignorar_reflexo"),
    ),
)

NOMES_TABELAS_AUDITADAS: tuple[str, ...] = tuple(t[0] for t in TABELAS_AUDITADAS)

OPERACOES_VALIDAS: tuple[str, ...] = ("INSERT", "UPDATE", "DELETE", "ACAO", "LEITURA")

ORIGENS_VALIDAS: tuple[str, ...] = ("trigger", "http", "sistema")


@dataclass
class AuditLog:
    operacao: str
    tabela: str
    origem: str = "http"
    registro_id: str | None = None
    ano: int | None = None
    mes: int | None = None
    acao: str = ""
    metodo_http: str | None = None
    rota: str | None = None
    status_http: int | None = None
    correlation_id: str | None = None
    resumo: str = ""
    dados_antes: Any = None
    dados_depois: Any = None


def deve_auditar_rota(rota: str) -> bool:
    """Retorna True se a rota HTTP deve gerar log de auditoria.

    Ignora arquivos estáticos, favicon e os próprios endpoints de consulta de
    logs (evita recursão/ruído ao abrir ou filtrar a tela de logs).
    """
    if not rota:
        return False
    if rota.startswith("/static/") or rota == "/favicon.ico":
        return False
    if rota == "/api/logs" or rota.startswith("/api/logs/"):
        return False
    return True


def _to_int_or_none(valor: Any) -> int | None:
    if valor in (None, ""):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _extrair_ano_mes(
    rota: str,
    query_params: dict | None,
    payload: dict | None,
) -> tuple[int | None, int | None]:
    """Extrai (ano, mes) do payload, query string ou segmentos numéricos da rota."""
    ano = None
    mes = None

    if isinstance(payload, dict):
        ano = _to_int_or_none(
            payload.get("ano")
            or payload.get("ano_destino")
            or payload.get("ano_criacao")
        )
        mes = _to_int_or_none(payload.get("mes") or payload.get("mes_inicio"))

    if isinstance(query_params, dict):
        if ano is None:
            ano = _to_int_or_none(query_params.get("ano"))
        if mes is None:
            mes = _to_int_or_none(query_params.get("mes"))

    # Padrões comuns de URL: /api/.../<ano>/<mes>/... ou /api/.../<ano>
    if ano is None:
        m = re.search(r"/(20\d{2}|19\d{2})(?:/(\d{1,2})(?:/|$)|(?:/|$))", rota)
        if m:
            ano = _to_int_or_none(m.group(1))
            if mes is None and m.group(2):
                cand_mes = _to_int_or_none(m.group(2))
                if cand_mes is not None and 1 <= cand_mes <= 12:
                    mes = cand_mes

    if mes is not None and not (1 <= mes <= 12):
        mes = None

    return ano, mes


# Mapeamento declarativo (DRY) de prefixos/rotas para (tabela, acao_base, rotulo_ptbr)
_ROTAS_SEMANTICAS: tuple[tuple[str, str, str, str], ...] = (
    ("/api/despesas_detalhe", "despesas", "despesa.detalhar", "Detalhe de despesas"),
    ("/api/despesa/lote", "despesas", "despesa.lote", "Despesas em lote"),
    ("/api/despesa", "despesas", "despesa", "Despesa"),
    ("/api/despesas", "despesas", "despesa", "Despesas"),
    ("/api/receita/lote", "receitas", "receita.lote", "Receitas em lote"),
    ("/api/receita", "receitas", "receita", "Receita"),
    ("/api/receitas", "receitas", "receita", "Receitas"),
    ("/api/categorias/reordenar", "categorias", "categoria.reordenar", "Reordenação de categorias"),
    ("/api/categoria", "categorias", "categoria", "Categoria"),
    ("/api/depositos_detalhe", "depositos_conta", "deposito.detalhar", "Detalhe de depósitos"),
    ("/api/deposito", "depositos_conta", "deposito", "Depósito em conta"),
    ("/api/movimentacao", "movimentacoes_mensais", "movimentacao", "Movimentação mensal"),
    ("/api/conta", "contas_correntes", "conta", "Conta corrente"),
    ("/api/fixa_excecao", "fixas_excecoes", "fixa_excecao", "Exceção de despesa fixa"),
    ("/api/fixa_aplicada_manual", "fixas_aplicadas_manual", "fixa_manual", "Fixa aplicada manualmente"),
    ("/api/fixa", "despesas_fixas_cartao", "fixa", "Despesa fixa"),
    ("/api/meta", "metas", "meta", "Meta financeira"),
    ("/api/pagamento_status/lote", "pagamento_status", "pagamento_status.lote", "Status de pagamento em lote"),
    ("/api/pagamento_status", "pagamento_status", "pagamento_status", "Status de pagamento"),
    ("/api/rendimentos/locais/reordenar", "rendimentos_locais", "rendimento_local.reordenar", "Reordenação de locais de rendimento"),
    ("/api/rendimentos/locais", "rendimentos_locais", "rendimento_local.listar", "Listagem de locais de rendimento"),
    ("/api/rendimentos_detalhe", "rendimentos_lancamentos", "rendimento.detalhar", "Detalhe de rendimentos"),
    ("/api/rendimento/lancamento/lote", "rendimentos_lancamentos", "rendimento.lote", "Lançamentos de rendimento em lote"),
    ("/api/rendimento/lancamento", "rendimentos_lancamentos", "rendimento", "Lançamento de rendimento"),
    ("/api/rendimento/local", "rendimentos_locais", "rendimento_local", "Local de rendimento"),
    ("/api/rendimento/projecao", "rendimentos_locais", "rendimento.projecao", "Taxa de projeção de rendimento"),
    ("/api/rendimentos", "rendimentos_lancamentos", "rendimento", "Rendimentos"),
    ("/api/duplicar_ano", "anos", "ano.duplicar", "Duplicação de ano"),
    ("/api/ano", "anos", "ano", "Ano"),
    ("/api/config", "config", "config", "Configuração"),
    ("/api/importar_csv", "csv", "csv.importar", "Importação de CSV"),
    ("/api/csv/undo", "csv", "csv.desfazer", "Desfazer importação CSV"),
    ("/api/exportar", "csv", "csv.exportar", "Exportação de CSV"),
    ("/api/db/exportar", "db_backup", "db.exportar", "Exportação de backup do banco"),
    ("/api/db/importar", "db_backup", "db.importar", "Importação de backup do banco"),
    ("/api/dados", "dashboard", "dashboard.carregar", "Carregamento do painel"),
    ("/api/busca", "busca", "dashboard.buscar", "Busca no painel"),
)

_VERBOS_METODO: dict[str, tuple[str, str]] = {
    "GET": ("consultar", "Consulta"),
    "POST": ("criar", "Criação/Ação"),
    "PUT": ("editar", "Edição"),
    "PATCH": ("editar", "Edição"),
    "DELETE": ("excluir", "Exclusão"),
}


def descrever_acao_http(
    metodo: str,
    rota: str,
    query_params: dict | None = None,
    payload: dict | None = None,
) -> tuple[str, str, str, int | None, int | None, str]:
    """Deriva (operacao, tabela, acao, ano, mes, resumo) para qualquer rota HTTP."""
    metodo_up = (metodo or "GET").upper()
    operacao = "LEITURA" if metodo_up in ("GET", "HEAD", "OPTIONS") else "ACAO"
    ano, mes = _extrair_ano_mes(rota, query_params, payload)

    if rota == "/":
        sufixo = f" (ano {ano})" if ano else ""
        return (operacao, "sistema", "home.abrir", ano, mes, f"Abertura da página inicial{sufixo}")

    tabela = "http"
    acao = f"http.{metodo_up.lower()}"
    rotulo = rota

    for prefixo, tbl, acao_base, desc in _ROTAS_SEMANTICAS:
        if rota == prefixo or rota.startswith(prefixo + "/"):
            tabela = tbl
            verbo_cod, verbo_pt = _VERBOS_METODO.get(metodo_up, ("executar", metodo_up))
            # Se a ação base já tem verbo (ex: csv.exportar, ano.duplicar), preserva
            acao = acao_base if "." in acao_base else f"{acao_base}.{verbo_cod}"
            rotulo = desc if "." in acao_base else f"{verbo_pt} — {desc}"
            break

    detalhes = []
    if ano and mes:
        detalhes.append(f"{mes:02d}/{ano}")
    elif ano:
        detalhes.append(str(ano))

    if isinstance(query_params, dict) and query_params.get("q"):
        detalhes.append(f"termo='{query_params['q']}'")
    elif isinstance(payload, dict):
        if "ano_origem" in payload and "ano_destino" in payload:
            detalhes.append(f"{payload['ano_origem']} -> {payload['ano_destino']}")
        elif payload.get("categoria"):
            detalhes.append(str(payload["categoria"]))
        elif payload.get("descricao"):
            detalhes.append(str(payload["descricao"]))
        elif payload.get("nome"):
            detalhes.append(str(payload["nome"]))
        if payload.get("valor") is not None:
            detalhes.append(f"valor={payload['valor']}")

    sufixo = f" ({', '.join(detalhes)})" if detalhes else ""
    resumo = f"{rotulo}{sufixo}"
    return (operacao, tabela, acao, ano, mes, resumo)


def sanitizar_payload(valor: Any, max_str: int = 1000, profundidade: int = 0) -> Any:
    """Sanitiza recursivamente payloads para gravação segura em JSON de log."""
    if profundidade > 5:
        return "[truncado]"
    if valor is None or isinstance(valor, (bool, int, float)):
        return valor
    if isinstance(valor, str):
        return valor if len(valor) <= max_str else valor[:max_str] + "...[truncado]"
    if isinstance(valor, dict):
        saida = {}
        for k, v in list(valor.items())[:100]:
            chave_str = str(k)
            if any(seg in chave_str.lower() for seg in ("password", "senha", "secret", "token")):
                saida[chave_str] = "***"
            else:
                saida[chave_str] = sanitizar_payload(v, max_str=max_str, profundidade=profundidade + 1)
        return saida
    if isinstance(valor, (list, tuple)):
        itens = [sanitizar_payload(v, max_str=max_str, profundidade=profundidade + 1) for v in valor[:50]]
        if len(valor) > 50:
            itens.append(f"...+{len(valor) - 50} itens")
        return itens
    return sanitizar_payload(str(valor), max_str=max_str, profundidade=profundidade + 1)


def calcular_diff_campos(antes: dict | None, depois: dict | None) -> list[dict]:
    """Calcula lista de alterações campo-a-campo entre dois snapshots JSON."""
    if not isinstance(antes, dict) or not isinstance(depois, dict):
        return []
    chaves = sorted(set(antes.keys()) | set(depois.keys()))
    diffs = []
    for chave in chaves:
        if chave == "data_alteracao":
            continue
        v_antes = antes.get(chave)
        v_depois = depois.get(chave)
        if v_antes != v_depois:
            diffs.append({"campo": chave, "antes": v_antes, "depois": v_depois})
    return diffs
