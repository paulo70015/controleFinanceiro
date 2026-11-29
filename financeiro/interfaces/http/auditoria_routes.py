"""
Blueprint HTTP e Middleware centralizado (DRY) de Auditoria.

- Rotas de consulta:
  - `GET /api/logs`: consulta paginada com filtros
  - `GET /api/logs/correlacao/<correlation_id>`: cadeia causal completa (ação + efeitos)
- Middleware (`registrar_middleware_auditoria`):
  - Intercepta automaticamente 100% das requisições (leituras e mutações)
  - Propaga `correlation_id` e `acao` para os triggers SQLite em mutações
  - Best-effort: falhas de auditoria nunca interrompem operações financeiras
"""

import logging
import uuid

from flask import Blueprint, g, jsonify, request

from financeiro.application.auditoria.use_cases import AuditoriaUseCases
from financeiro.domain.auditoria.entities import descrever_acao_http, deve_auditar_rota
from financeiro.infrastructure.repository_factory import get_auditoria_repository

logger = logging.getLogger(__name__)

_METODOS_MUTACAO = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _extrair_payload_request():
    if request.is_json:
        return request.get_json(silent=True)
    if request.form:
        return request.form.to_dict(flat=True)
    return None


def _extrair_arquivos_request():
    if not request.files:
        return None
    return {
        campo: (arquivo.filename or "arquivo")
        for campo, arquivo in request.files.items()
    }


def _extrair_resumo_resposta(response):
    """Extrai um resumo seguro da resposta JSON sem consumir downloads binários."""
    if not response.is_json or response.direct_passthrough:
        return None
    corpo = response.get_json(silent=True)
    if isinstance(corpo, dict):
        # Evita duplicar payloads gigantes de dashboard/detalhes em leituras
        if request.method in _METODOS_MUTACAO:
            chaves_relevantes = ("ok", "id", "ids", "erro", "importados", "desfeito", "bak_disponivel")
            resumo = {k: corpo[k] for k in chaves_relevantes if k in corpo}
            return resumo or None
        if "resultados" in corpo and isinstance(corpo["resultados"], list):
            return {"qtd_resultados": len(corpo["resultados"])}
        if "erro" in corpo:
            return {"erro": corpo["erro"]}
    elif isinstance(corpo, list):
        return {"qtd_itens": len(corpo)}
    return None


def create_auditoria_blueprint(client_factory=None):
    bp = Blueprint("auditoria", __name__)
    use_cases = AuditoriaUseCases(get_auditoria_repository())

    @bp.route("/api/logs")
    def listar_logs():
        params = {
            "ano": request.args.get("ano"),
            "mes": request.args.get("mes"),
            "tabela": request.args.get("tabela"),
            "operacao": request.args.get("operacao"),
            "origem": request.args.get("origem"),
            "correlation_id": request.args.get("correlation_id"),
            "busca": request.args.get("busca"),
            "data_inicio": request.args.get("data_inicio"),
            "data_fim": request.args.get("data_fim"),
            "limite": request.args.get("limite"),
            "offset": request.args.get("offset"),
        }
        return jsonify(use_cases.listar_logs(params))

    @bp.route("/api/logs/correlacao/<string:correlation_id>")
    def detalhar_correlacao(correlation_id):
        itens = use_cases.detalhar_correlacao(correlation_id)
        return jsonify({"correlation_id": correlation_id, "itens": itens})

    return bp


def registrar_middleware_auditoria(flask_app) -> None:
    """Registra hooks Flask `before_request`, `after_request` e `teardown_request`."""
    use_cases = AuditoriaUseCases(get_auditoria_repository())

    @flask_app.before_request
    def _auditoria_before_request():
        if not deve_auditar_rota(request.path):
            return
        try:
            correlation_id = uuid.uuid4().hex[:12]
            payload = _extrair_payload_request()
            query_params = request.args.to_dict(flat=True) if request.args else None
            arquivos = _extrair_arquivos_request()

            g.audit_correlation_id = correlation_id
            g.audit_payload = payload
            g.audit_query = query_params
            g.audit_arquivos = arquivos
            g.audit_contexto_ativo = False

            if request.method in _METODOS_MUTACAO:
                _, _, acao, _, _, _ = descrever_acao_http(
                    metodo=request.method,
                    rota=request.path,
                    query_params=query_params,
                    payload=payload if isinstance(payload, dict) else None,
                )
                use_cases.iniciar_contexto(correlation_id=correlation_id, acao=acao)
                g.audit_contexto_ativo = True
        except Exception as exc:
            logger.warning("Auditoria before_request falhou: %s", exc)

    @flask_app.after_request
    def _auditoria_after_request(response):
        correlation_id = getattr(g, "audit_correlation_id", None)
        if not correlation_id or not deve_auditar_rota(request.path):
            return response
        try:
            if getattr(g, "audit_contexto_ativo", False):
                use_cases.encerrar_contexto()
                g.audit_contexto_ativo = False

            use_cases.registrar_requisicao_http(
                metodo=request.method,
                rota=request.path,
                status_http=response.status_code,
                correlation_id=correlation_id,
                query_params=getattr(g, "audit_query", None),
                payload=getattr(g, "audit_payload", None),
                arquivos=getattr(g, "audit_arquivos", None),
                resposta_resumo=_extrair_resumo_resposta(response),
            )
        except Exception as exc:
            logger.warning("Auditoria after_request falhou: %s", exc)
        return response

    @flask_app.teardown_request
    def _auditoria_teardown_request(exc=None):
        if getattr(g, "audit_contexto_ativo", False):
            use_cases.encerrar_contexto()
            g.audit_contexto_ativo = False
