"""
Casos de uso de Auditoria (DDD — camada de aplicação, zero import de Flask/SQLite).
"""

import json
import logging
from typing import Any

from financeiro.domain.auditoria.entities import (
    AuditLog,
    NOMES_TABELAS_AUDITADAS,
    OPERACOES_VALIDAS,
    ORIGENS_VALIDAS,
    calcular_diff_campos,
    descrever_acao_http,
    sanitizar_payload,
)

logger = logging.getLogger(__name__)


def _parse_json_Seguro(valor: Any) -> Any:
    if not isinstance(valor, str):
        return valor
    texto = valor.strip()
    if not texto:
        return None
    try:
        return json.loads(texto)
    except (ValueError, TypeError):
        return valor


def _enriquecer_item(item: dict) -> dict:
    """Converte strings JSON de `dados_antes`/`dados_depois` e anexa `diff`."""
    enriquecido = dict(item)
    antes = _parse_json_Seguro(enriquecido.get("dados_antes"))
    depois = _parse_json_Seguro(enriquecido.get("dados_depois"))
    enriquecido["dados_antes"] = antes
    enriquecido["dados_depois"] = depois
    enriquecido["diff"] = (
        calcular_diff_campos(antes, depois)
        if enriquecido.get("operacao") == "UPDATE"
        else []
    )
    return enriquecido


def _parse_int_opcional(valor: Any) -> int | None:
    if valor in (None, ""):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


class AuditoriaUseCases:
    def __init__(self, repository):
        self.repository = repository

    def iniciar_contexto(self, correlation_id: str, acao: str = "") -> None:
        try:
            self.repository.set_contexto(correlation_id=correlation_id, acao=acao)
        except Exception as exc:
            logger.warning("Auditoria: falha ao iniciar contexto (%s): %s", acao, exc)

    def encerrar_contexto(self) -> None:
        try:
            self.repository.clear_contexto()
        except Exception as exc:
            logger.warning("Auditoria: falha ao encerrar contexto: %s", exc)

    def registrar_requisicao_http(
        self,
        metodo: str,
        rota: str,
        status_http: int,
        correlation_id: str | None = None,
        query_params: dict | None = None,
        payload: Any = None,
        arquivos: dict | None = None,
        resposta_resumo: Any = None,
    ) -> int | None:
        """Registra um evento de alto nível da requisição HTTP (leituras e mutações)."""
        operacao, tabela, acao, ano, mes, resumo = descrever_acao_http(
            metodo=metodo,
            rota=rota,
            query_params=query_params,
            payload=payload if isinstance(payload, dict) else None,
        )

        detalhes: dict[str, Any] = {}
        if query_params:
            detalhes["query"] = sanitizar_payload(query_params)
        if payload not in (None, {}, []):
            detalhes["payload"] = sanitizar_payload(payload)
        if arquivos:
            detalhes["arquivos"] = sanitizar_payload(arquivos)
        if resposta_resumo is not None:
            detalhes["resposta"] = sanitizar_payload(resposta_resumo)

        registro_id = None
        if isinstance(resposta_resumo, dict) and resposta_resumo.get("id") is not None:
            registro_id = str(resposta_resumo["id"])

        log = AuditLog(
            origem="http",
            operacao=operacao,
            tabela=tabela,
            registro_id=registro_id,
            ano=ano,
            mes=mes,
            acao=acao,
            metodo_http=(metodo or "GET").upper(),
            rota=rota,
            status_http=int(status_http) if status_http is not None else None,
            correlation_id=correlation_id,
            resumo=resumo,
            dados_antes=None,
            dados_depois=detalhes or None,
        )
        try:
            return self.repository.registrar(log)
        except Exception as exc:
            logger.warning("Auditoria: falha ao registrar requisição %s %s: %s", metodo, rota, exc)
            return None

    def registrar_evento(
        self,
        operacao: str,
        tabela: str,
        resumo: str,
        origem: str = "sistema",
        acao: str = "",
        registro_id: str | None = None,
        ano: int | None = None,
        mes: int | None = None,
        correlation_id: str | None = None,
        dados_antes: Any = None,
        dados_depois: Any = None,
    ) -> int | None:
        """Ponto DRY para registrar qualquer evento customizado no sistema."""
        log = AuditLog(
            origem=origem,
            operacao=operacao,
            tabela=tabela,
            registro_id=registro_id,
            ano=ano,
            mes=mes,
            acao=acao or f"{origem}.{tabela}.{operacao.lower()}",
            correlation_id=correlation_id,
            resumo=resumo,
            dados_antes=sanitizar_payload(dados_antes) if dados_antes is not None else None,
            dados_depois=sanitizar_payload(dados_depois) if dados_depois is not None else None,
        )
        try:
            return self.repository.registrar(log)
        except Exception as exc:
            logger.warning("Auditoria: falha ao registrar evento %s: %s", acao, exc)
            return None

    def listar_logs(self, params: dict) -> dict:
        """Lista logs com paginação, filtros validados e metadados para a UI."""
        limite = _parse_int_opcional(params.get("limite")) or 50
        limite = max(1, min(limite, 200))
        offset = _parse_int_opcional(params.get("offset")) or 0
        offset = max(0, offset)

        filtros = {
            "ano": _parse_int_opcional(params.get("ano")),
            "mes": _parse_int_opcional(params.get("mes")),
            "tabela": (params.get("tabela") or "").strip() or None,
            "operacao": (params.get("operacao") or "").strip().upper() or None,
            "origem": (params.get("origem") or "").strip().lower() or None,
            "correlation_id": (params.get("correlation_id") or "").strip() or None,
            "busca": (params.get("busca") or "").strip() or None,
            "data_inicio": (params.get("data_inicio") or "").strip() or None,
            "data_fim": (params.get("data_fim") or "").strip() or None,
            "limite": limite,
            "offset": offset,
        }

        resultado = self.repository.listar(filtros)
        itens = [_enriquecer_item(item) for item in resultado.get("itens", [])]

        tabelas_disponiveis = sorted(
            set(NOMES_TABELAS_AUDITADAS) | {"dashboard", "busca", "csv", "db_backup", "sistema"}
        )

        return {
            "itens": itens,
            "total": resultado.get("total", len(itens)),
            "limite": limite,
            "offset": offset,
            "filtros_disponiveis": {
                "tabelas": tabelas_disponiveis,
                "operacoes": list(OPERACOES_VALIDAS),
                "origens": list(ORIGENS_VALIDAS),
            },
        }

    def detalhar_correlacao(self, correlation_id: str) -> list[dict]:
        """Retorna todos os eventos (HTTP + triggers) ligados por um `correlation_id`."""
        cid = (correlation_id or "").strip()
        if not cid:
            return []
        rows = self.repository.obter_por_correlation(cid)
        return [_enriquecer_item(item) for item in rows]
