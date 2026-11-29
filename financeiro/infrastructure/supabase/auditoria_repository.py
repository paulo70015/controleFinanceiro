"""
Repositório Supabase (PostgreSQL) de Auditoria (`audit_logs`).
"""

import json
import re

from financeiro.domain.auditoria.entities import AuditLog
from financeiro.infrastructure.supabase.client import Client


def _serialize_json(valor) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False, default=str)


def _sanitizar_termo_postgrest(termo: str) -> str:
    """Remove caracteres reservados da sintaxe `.or_()` do PostgREST."""
    return re.sub(r"[,()\\]", " ", termo).strip()


class SupabaseAuditoriaRepository:
    def __init__(self, client_factory):
        self.client_factory = client_factory

    def set_contexto(self, correlation_id: str | None, acao: str = "") -> None:
        """No-op em PostgREST stateless (triggers PG usam `current_setting(..., true)`)."""
        return None

    def clear_contexto(self) -> None:
        """No-op em PostgREST stateless."""
        return None

    def registrar(self, log: AuditLog) -> int | None:
        """Insere uma entrada em `audit_logs` via PostgREST."""
        client: Client = self.client_factory()
        payload = {
            "origem": log.origem,
            "operacao": log.operacao,
            "tabela": log.tabela,
            "registro_id": str(log.registro_id) if log.registro_id is not None else None,
            "ano": log.ano,
            "mes": log.mes,
            "acao": log.acao,
            "metodo_http": log.metodo_http,
            "rota": log.rota,
            "status_http": log.status_http,
            "correlation_id": log.correlation_id,
            "resumo": log.resumo,
            "dados_antes": _serialize_json(log.dados_antes),
            "dados_depois": _serialize_json(log.dados_depois),
        }
        res = client.table("audit_logs").insert(payload).execute()
        if res.data:
            return res.data[0].get("id")
        return None

    def listar(self, filtros: dict) -> dict:
        """Consulta paginada com filtros via PostgREST."""
        client: Client = self.client_factory()
        limite = int(filtros.get("limite", 50))
        offset = int(filtros.get("offset", 0))

        query = client.table("audit_logs").select("*", count="exact")

        if filtros.get("ano") is not None:
            query = query.eq("ano", filtros["ano"])
        if filtros.get("mes") is not None:
            query = query.eq("mes", filtros["mes"])
        if filtros.get("tabela"):
            query = query.eq("tabela", filtros["tabela"])
        if filtros.get("operacao"):
            query = query.eq("operacao", filtros["operacao"])
        if filtros.get("origem"):
            query = query.eq("origem", filtros["origem"])
        if filtros.get("correlation_id"):
            query = query.eq("correlation_id", filtros["correlation_id"])
        if filtros.get("data_inicio"):
            query = query.gte("criado_em", f"{filtros['data_inicio']}T00:00:00")
        if filtros.get("data_fim"):
            query = query.lte("criado_em", f"{filtros['data_fim']}T23:59:59")
        if filtros.get("busca"):
            termo = _sanitizar_termo_postgrest(filtros["busca"])
            if termo:
                like = f"*{termo}*"
                query = query.or_(
                    f"resumo.ilike.{like},"
                    f"acao.ilike.{like},"
                    f"rota.ilike.{like},"
                    f"tabela.ilike.{like},"
                    f"correlation_id.ilike.{like},"
                    f"dados_antes.ilike.{like},"
                    f"dados_depois.ilike.{like}"
                )

        res = query.order("id", desc=True).range(offset, offset + limite - 1).execute()
        itens = res.data or []
        total = res.count if res.count is not None else len(itens)
        return {
            "itens": itens,
            "total": int(total),
        }

    def obter_por_correlation(self, correlation_id: str) -> list[dict]:
        """Retorna toda a cadeia causal associada a um `correlation_id`."""
        client: Client = self.client_factory()
        res = (
            client.table("audit_logs")
            .select("*")
            .eq("correlation_id", correlation_id)
            .order("id", desc=False)
            .execute()
        )
        return res.data or []
