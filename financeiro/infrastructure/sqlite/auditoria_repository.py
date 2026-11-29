"""
Repositório SQLite de Auditoria (`audit_logs` e `audit_contexto`).
"""

import json
import logging

from financeiro.domain.auditoria.entities import AuditLog

logger = logging.getLogger(__name__)


def _serialize_json(valor) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False, default=str)


class SQLiteAuditoriaRepository:
    def __init__(self, connection_factory):
        self.connection_factory = connection_factory

    def set_contexto(self, correlation_id: str | None, acao: str = "") -> None:
        """Grava o contexto da requisição ativa para que triggers SQLite herdem
        `correlation_id` e `acao` sem depender de UDFs Python."""
        conn = self.connection_factory()
        try:
            conn.execute(
                """INSERT INTO audit_contexto(id, correlation_id, acao)
                VALUES(1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    correlation_id = excluded.correlation_id,
                    acao = excluded.acao""",
                (correlation_id, acao or ""),
            )
            conn.commit()
        finally:
            conn.close()

    def clear_contexto(self) -> None:
        """Limpa o contexto ativo após o término da requisição."""
        conn = self.connection_factory()
        try:
            conn.execute("DELETE FROM audit_contexto WHERE id = 1")
            conn.commit()
        finally:
            conn.close()

    def registrar(self, log: AuditLog) -> int | None:
        """Insere uma entrada em `audit_logs` e retorna o ID criado."""
        conn = self.connection_factory()
        try:
            cur = conn.execute(
                """INSERT INTO audit_logs(
                    origem, operacao, tabela, registro_id, ano, mes, acao,
                    metodo_http, rota, status_http, correlation_id, resumo,
                    dados_antes, dados_depois
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    log.origem,
                    log.operacao,
                    log.tabela,
                    str(log.registro_id) if log.registro_id is not None else None,
                    log.ano,
                    log.mes,
                    log.acao,
                    log.metodo_http,
                    log.rota,
                    log.status_http,
                    log.correlation_id,
                    log.resumo,
                    _serialize_json(log.dados_antes),
                    _serialize_json(log.dados_depois),
                ),
            )
            log_id = cur.lastrowid
            conn.commit()
            return log_id
        finally:
            conn.close()

    def listar(self, filtros: dict) -> dict:
        """Consulta paginada com filtros sobre `audit_logs`."""
        where_clauses = []
        params: list = []

        if filtros.get("ano") is not None:
            where_clauses.append("ano = ?")
            params.append(filtros["ano"])
        if filtros.get("mes") is not None:
            where_clauses.append("mes = ?")
            params.append(filtros["mes"])
        if filtros.get("tabela"):
            where_clauses.append("tabela = ?")
            params.append(filtros["tabela"])
        if filtros.get("operacao"):
            where_clauses.append("operacao = ?")
            params.append(filtros["operacao"])
        if filtros.get("origem"):
            where_clauses.append("origem = ?")
            params.append(filtros["origem"])
        if filtros.get("correlation_id"):
            where_clauses.append("correlation_id = ?")
            params.append(filtros["correlation_id"])
        if filtros.get("data_inicio"):
            where_clauses.append("criado_em >= ?")
            params.append(f"{filtros['data_inicio']} 00:00:00")
        if filtros.get("data_fim"):
            where_clauses.append("criado_em <= ?")
            params.append(f"{filtros['data_fim']} 23:59:59")
        if filtros.get("busca"):
            termo = f"%{filtros['busca'].lower()}%"
            where_clauses.append(
                "("
                "LOWER(COALESCE(resumo, '')) LIKE ? OR "
                "LOWER(COALESCE(acao, '')) LIKE ? OR "
                "LOWER(COALESCE(rota, '')) LIKE ? OR "
                "LOWER(COALESCE(tabela, '')) LIKE ? OR "
                "LOWER(COALESCE(registro_id, '')) LIKE ? OR "
                "LOWER(COALESCE(correlation_id, '')) LIKE ? OR "
                "LOWER(COALESCE(dados_antes, '')) LIKE ? OR "
                "LOWER(COALESCE(dados_depois, '')) LIKE ?"
                ")"
            )
            params.extend([termo] * 8)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        limite = int(filtros.get("limite", 50))
        offset = int(filtros.get("offset", 0))

        conn = self.connection_factory()
        try:
            total = conn.execute(
                f"SELECT COUNT(*) FROM audit_logs {where_sql}",
                params,
            ).fetchone()[0]

            rows = conn.execute(
                f"""SELECT * FROM audit_logs
                {where_sql}
                ORDER BY id DESC
                LIMIT ? OFFSET ?""",
                [*params, limite, offset],
            ).fetchall()

            return {
                "itens": [dict(r) for r in rows],
                "total": int(total),
            }
        finally:
            conn.close()

    def obter_por_correlation(self, correlation_id: str) -> list[dict]:
        """Retorna toda a cadeia causal associada a um `correlation_id` em ordem cronológica."""
        conn = self.connection_factory()
        try:
            rows = conn.execute(
                "SELECT * FROM audit_logs WHERE correlation_id = ? ORDER BY id ASC",
                (correlation_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
