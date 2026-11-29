"""
Repositório de Dashboard - Supabase
Migrado de SQLite para PostgreSQL via Supabase
"""

import logging
from datetime import datetime

from postgrest.exceptions import APIError
from financeiro.domain.busca import filtrar_busca_ano
from financeiro.infrastructure.fixas_utils import eh_soma_fixas, subtrair_soma_fixas_ocultas

from financeiro.infrastructure.supabase.client import Client

logger = logging.getLogger(__name__)


class SupabaseDashboardRepository:
    def __init__(self, client_factory, meses):
        self.client_factory = client_factory
        self.meses = meses

    def get_dados_ano(self, ano: int) -> dict:
        """Retorna todos os dados necessários para renderizar o dashboard de um ano"""
        client: Client = self.client_factory()
        rendimentos_realizados_sincronizados = self._sync_rendimentos_realizados(client, ano)
        
        # Categorias
        cats_response = client.table("categorias") \
            .select("id, nome, inclui_fixas, conta_vinculada_id, tooltip, is_cartao, permite_multiplos") \
            .eq("ano", ano) \
            .order("ordem") \
            .execute()
        cats = cats_response.data
        
        # Despesas agregadas por mês e categoria
        desp_response = client.table("despesas") \
            .select("mes, categoria, valor, ignorar_total, nota, data_alteracao") \
            .eq("ano", ano) \
            .execute()
        
        despesas = {}
        for r in desp_response.data:
            cat = r["categoria"]
            mes = r["mes"]
            valor = r["valor"] if not r["ignorar_total"] else 0
            valor_ignorado = r["valor"] if r["ignorar_total"] else 0
            
            if cat not in despesas:
                despesas[cat] = {}
            if mes not in despesas[cat]:
                despesas[cat][mes] = {"valor": 0, "valor_ignorado": 0, "notas": [], "last_modified": None}
            
            despesas[cat][mes]["valor"] += valor
            despesas[cat][mes]["valor_ignorado"] += valor_ignorado
            
            # Formatar nota
            if r["ignorar_total"]:
                nota_fmt = f"💳 {r['nota'].strip() or 'Cartão'} (R$ {r['valor']:.2f})"
                despesas[cat][mes]["notas"].append(nota_fmt)
            elif r["nota"] and r["nota"].strip():
                despesas[cat][mes]["notas"].append(r["nota"].strip())
            
            # Última modificação
            if r["data_alteracao"] and (not despesas[cat][mes]["last_modified"] or r["data_alteracao"] > despesas[cat][mes]["last_modified"]):
                despesas[cat][mes]["last_modified"] = r["data_alteracao"]
        
        # Converter notas de lista para string
        for cat in despesas:
            for mes in despesas[cat]:
                despesas[cat][mes]["notas"] = "\n".join(despesas[cat][mes]["notas"])
        
        # Receitas agregadas por mês
        rec_response = client.table("receitas") \
            .select("mes, valor, data_alteracao, status") \
            .eq("ano", ano) \
            .execute()
        
        receitas = {}
        receitas_mod = {}
        receitas_status = {}
        for r in rec_response.data:
            mes = r["mes"]
            receitas[mes] = receitas.get(mes, 0) + r["valor"]
            
            if r["data_alteracao"] and (mes not in receitas_mod or r["data_alteracao"] > receitas_mod[mes]):
                receitas_mod[mes] = r["data_alteracao"]
            
            if mes not in receitas_status or r["status"] > receitas_status[mes]:
                receitas_status[mes] = r["status"]
        
        # Fixas
        fixas_response = client.table("despesas_fixas_cartao") \
            .select("*") \
            .eq("ativa", 1) \
            .eq("ano", ano) \
            .order("dia") \
            .execute()
        fixas = fixas_response.data
        
        # Metas — aparecem nos anos criados entre ano_criacao e ano_meta
        # (ano informativo: a meta nao cria ano; so aparece onde ele existe)
        metas_response = client.table("metas") \
            .select("*") \
            .lte("ano_criacao", ano) \
            .or_(f"ano_meta.gte.{ano},ano_meta.is.null") \
            .order("concluida") \
            .order("ano_meta") \
            .execute()
        metas = metas_response.data
        
        # Contas
        contas_response = client.table("contas_correntes") \
            .select("id, nome, ordem, saldo_inicial") \
            .order("ordem") \
            .execute()
        contas = contas_response.data
        
        # Movimentações mensais
        mov_response = client.table("movimentacoes_mensais") \
            .select("id, mes, conta_id, valor, nota, tipo, rendimento_lancamento_id") \
            .eq("ano", ano) \
            .order("id") \
            .execute()
        movimentacoes = {}
        for r in mov_response.data:
            mes = r["mes"]
            item = {
                "id": r["id"],
                "conta_id": r["conta_id"],
                "valor": r["valor"],
                "nota": r["nota"],
                "tipo": r.get("tipo") or "",
                "rendimento_lancamento_id": r.get("rendimento_lancamento_id"),
            }
            bucket = movimentacoes.setdefault(mes, {"valor": 0.0, "items": []})
            bucket["valor"] += item["valor"]
            bucket["items"].append(item)
        
        # Depósitos agregados por mês e conta
        dep_response = client.table("depositos_conta") \
            .select("mes, conta_id, valor") \
            .eq("ano", ano) \
            .execute()
        
        movimentos = {}
        for r in dep_response.data:
            cid = str(r["conta_id"])
            mes = r["mes"]
            if cid not in movimentos:
                movimentos[cid] = {}
            movimentos[cid][mes] = movimentos[cid].get(mes, 0) + r["valor"]
        
        # Adicionar movimentações mensais aos movimentos
        for mes, mv in movimentacoes.items():
            for item in mv["items"]:
                cid = str(item["conta_id"])
                if cid not in movimentos:
                    movimentos[cid] = {}
                movimentos[cid][mes] = movimentos[cid].get(mes, 0) + item["valor"]
        
        # Calcular saldos acumulados
        saldos = {}
        saldos_ini = self._saldos_iniciais(client, contas, ano)
        for conta in contas:
            cid = str(conta["id"])
            si = saldos_ini[cid]
            mov = movimentos.get(cid, {})
            saldo = si
            saldos[cid] = {}
            for m in range(1, 13):
                saldo = round(saldo + mov.get(m, 0), 2)
                saldos[cid][m] = saldo
        
        # Anos — fonte da verdade: tabela `anos`
        anos_resp = client.table("anos").select("ano").execute()
        anos_list = sorted(
            {int(r["ano"]) for r in (anos_resp.data or []) if r.get("ano") is not None},
            reverse=True
        )

        # Config
        cfg_response = client.table("config").select("chave, valor").execute()
        config = {r["chave"]: r["valor"] for r in cfg_response.data}
        
        # Adicionar dia_inicio_mes_fiscal padrão se não existir
        if "dia_inicio_mes_fiscal" not in config:
            config["dia_inicio_mes_fiscal"] = "25"
        
        # Exceções de fixas
        exc_response = client.table("fixas_excecoes") \
            .select("mes, cat_id") \
            .eq("ano", ano) \
            .execute()
        fixas_excecoes = {f"{r['cat_id']}_{r['mes']}": True for r in exc_response.data}

        # Lançamentos internos "Soma das Despesas Fixas" materializados pelo
        # status de pagamento não devem ser contabilizados quando a fixa da
        # célula está excluída (ver financeiro/infrastructure/fixas_utils.py).
        if desp_response.data and cats:
            cat_id_por_nome = {c["nome"]: c["id"] for c in cats}
            somas_por_celula = {}
            for r in desp_response.data:
                if eh_soma_fixas(r.get("nota")) and not r.get("ignorar_total"):
                    chave = (r["categoria"], r["mes"])
                    somas_por_celula[chave] = somas_por_celula.get(chave, 0) + float(r["valor"] or 0)
            somas = [
                {"categoria": categoria, "mes": mes, "total": total}
                for (categoria, mes), total in somas_por_celula.items()
            ]
            subtrair_soma_fixas_ocultas(despesas, somas, fixas_excecoes, cat_id_por_nome)

        # Fixas aplicadas manualmente
        fixas_manual_response = client.table("fixas_aplicadas_manual") \
            .select("mes, fixa_id") \
            .eq("ano", ano) \
            .execute()
        fixas_aplicadas_manual = {f"{r['fixa_id']}_{r['mes']}": True for r in fixas_manual_response.data}

        # Status de pagamento
        pg_response = client.table("pagamento_status") \
            .select("mes, categoria, status") \
            .eq("ano", ano) \
            .execute()
        pagamentos = {}
        for r in pg_response.data:
            if r["categoria"] not in pagamentos:
                pagamentos[r["categoria"]] = {}
            pagamentos[r["categoria"]][r["mes"]] = r["status"]

        rend_realizados_response = client.table("rendimentos_realizados") \
            .select("mes, status") \
            .eq("ano", ano) \
            .execute()
        rendimentos_realizados = {r["mes"]: int(r["status"] or 0) for r in rend_realizados_response.data}
        if not rendimentos_realizados_sincronizados:
            rendimentos_realizados = self._rendimentos_realizados_calendario(ano)
        
        # Rendimentos - locais
        rend_locais_response = client.table("rendimentos_locais") \
            .select("id, ano, nome, ordem, projecao_taxa, conta_vinculada_id") \
            .eq("ano", ano) \
            .order("ordem") \
            .order("id") \
            .execute()
        rend_locais = rend_locais_response.data
        
        # Rendimentos - lançamentos agregados
        rend_response = client.table("rendimentos_lancamentos") \
            .select("mes, local_id, tipo, valor, nota, data_alteracao") \
            .eq("ano", ano) \
            .execute()
        
        rendimentos = {}
        for r in rend_response.data:
            local_id = str(r["local_id"])
            mes = r["mes"]
            
            if local_id not in rendimentos:
                rendimentos[local_id] = {}
            if mes not in rendimentos[local_id]:
                rendimentos[local_id][mes] = {
                    "aporte": 0.0,
                    "rendimento": 0.0,
                    "saque": 0.0,
                    "projecao": 0.0,
                    "qtd_rendimentos": 0,
                    "last_modified": None
                }
            
            if r["tipo"] == "aporte":
                rendimentos[local_id][mes]["aporte"] += r["valor"]
            elif r["tipo"] == "saque":
                rendimentos[local_id][mes]["saque"] += r["valor"]
            elif r["tipo"] == "rendimento":
                if r["nota"] == "Projeção":
                    rendimentos[local_id][mes]["projecao"] += r["valor"]
                else:
                    rendimentos[local_id][mes]["rendimento"] += r["valor"]
                    rendimentos[local_id][mes]["qtd_rendimentos"] += 1
            
            if r["data_alteracao"] and (not rendimentos[local_id][mes]["last_modified"] or r["data_alteracao"] > rendimentos[local_id][mes]["last_modified"]):
                rendimentos[local_id][mes]["last_modified"] = r["data_alteracao"]
        
        return {
            "anos": anos_list,
            "categorias": cats,
            "despesas": despesas,
            "receitas": receitas,
            "receitas_mod": receitas_mod,
            "receitas_status": receitas_status,
            "fixas": fixas,
            "metas": metas,
            "meses": self.meses,
            "contas": contas,
            "movimentos": movimentos,
            "saldos": saldos,
            "saldos_ini": saldos_ini,
            "movimentacoes": movimentacoes,
            "config": config,
            "fixas_excecoes": fixas_excecoes,
            "fixas_aplicadas_manual": fixas_aplicadas_manual,
            "pagamentos": pagamentos,
            "rendimentos_realizados": rendimentos_realizados,
            "rendimentos_locais": rend_locais,
            "rendimentos": rendimentos,
        }

    def _meses_rendimentos_realizados(self, ano: int) -> list[int]:
        hoje = datetime.now()
        if ano < hoje.year:
            return list(range(1, 13))
        if ano > hoje.year:
            return []
        return list(range(1, hoje.month))

    def _rendimentos_realizados_calendario(self, ano: int) -> dict[int, int]:
        return {mes: 1 for mes in self._meses_rendimentos_realizados(ano)}

    def _sync_rendimentos_realizados(self, client: Client, ano: int) -> bool:
        meses_realizados = self._meses_rendimentos_realizados(ano)
        data_alteracao = datetime.now().isoformat()
        try:
            # Hot path: evita escritas desnecessárias no GET quando já sincronizado
            anos_response = client.table("anos").select("ano").eq("ano", ano).execute()
            if not anos_response.data:
                client.table("anos").upsert({"ano": ano}).execute()

            existentes_response = client.table("rendimentos_realizados") \
                .select("mes, status") \
                .eq("ano", ano) \
                .execute()
            atuais = {
                int(r["mes"]): int(r["status"] or 0)
                for r in (existentes_response.data or [])
                if r.get("mes") is not None
            }
            esperados = {mes: 1 for mes in meses_realizados}
            if atuais == esperados:
                return True

            if meses_realizados:
                client.table("rendimentos_realizados").upsert(
                    [
                        {
                            "ano": ano,
                            "mes": mes,
                            "status": 1,
                            "data_alteracao": data_alteracao,
                        }
                        for mes in meses_realizados
                    ],
                    on_conflict="ano,mes",
                ).execute()
                meses_para_remover = sorted(set(atuais) - set(meses_realizados))
                if meses_para_remover:
                    client.table("rendimentos_realizados") \
                        .delete() \
                        .eq("ano", ano) \
                        .in_("mes", meses_para_remover) \
                        .execute()
            else:
                client.table("rendimentos_realizados") \
                    .delete() \
                    .eq("ano", ano) \
                    .execute()
        except APIError as exc:
            if getattr(exc, "code", None) != "42501":
                raise
            logger.warning(
                "Sem permissao RLS para sincronizar rendimentos_realizados no Supabase; "
                "usando calendario calculado em memoria. Detalhe: %s",
                exc,
            )
            return False
        return True

    def _saldos_iniciais(self, client: Client, contas: list, ano_alvo: int) -> dict:
        """Saldos iniciais de todas as contas em 2 requisições.

        Antes: 4 requisições por conta (MIN/MIN/SUM/SUM) — N contas => 4N
        round-trips de rede por carga do dashboard. Agora: 2 requisições
        (uma por tabela) com agregação em memória.
        """
        dep_response = client.table("depositos_conta") \
            .select("conta_id, ano, valor") \
            .lt("ano", ano_alvo) \
            .execute()
        mov_response = client.table("movimentacoes_mensais") \
            .select("conta_id, ano, valor") \
            .lt("ano", ano_alvo) \
            .execute()

        def _agregar(rows):
            por_conta = {}
            for r in rows:
                item = por_conta.setdefault(r["conta_id"], {"primeiro": None, "total": 0.0})
                item["total"] += r["valor"] or 0
                if item["primeiro"] is None or r["ano"] < item["primeiro"]:
                    item["primeiro"] = r["ano"]
            return por_conta

        dep = _agregar(dep_response.data or [])
        mov = _agregar(mov_response.data or [])

        saldos_ini = {}
        for conta in contas:
            cid = str(conta["id"])
            d = dep.get(conta["id"])
            m = mov.get(conta["id"])
            anos_ant = [
                x for x in (d["primeiro"] if d else None, m["primeiro"] if m else None)
                if x is not None
            ]
            saldo = conta.get("saldo_inicial") or 0.0
            if anos_ant:
                saldo += (d["total"] if d else 0) + (m["total"] if m else 0)
            saldos_ini[cid] = round(saldo, 2)
        return saldos_ini

    def is_ano_bloqueado(self, ano: int) -> bool:
        """Verifica se o ano está bloqueado"""
        client: Client = self.client_factory()
        
        chave = f"ano_bloqueado_{ano}"
        response = client.table("config") \
            .select("valor") \
            .eq("chave", chave) \
            .execute()
        
        if response.data:
            valor = response.data[0]["valor"]
            return str(valor) == "1"
        return False

    def buscar_no_ano(self, ano: int, termo: str) -> list[dict]:
        """Busca lançamentos, categorias, locais, fixas e metas no ano selecionado."""
        client: Client = self.client_factory()
        categorias = (
            client.table("categorias")
            .select("id, nome, tooltip")
            .eq("ano", ano)
            .order("ordem")
            .execute()
            .data
            or []
        )
        despesas = (
            client.table("despesas")
            .select("id, mes, categoria, valor, nota, ignorar_total")
            .eq("ano", ano)
            .order("mes")
            .order("id")
            .execute()
            .data
            or []
        )
        receitas = (
            client.table("receitas")
            .select("id, mes, descricao, valor, nota")
            .eq("ano", ano)
            .order("mes")
            .order("id")
            .execute()
            .data
            or []
        )
        contas = (
            client.table("contas_correntes")
            .select("id, nome, saldo_inicial")
            .order("ordem")
            .execute()
            .data
            or []
        )
        depositos = (
            client.table("depositos_conta")
            .select("id, mes, conta_id, valor, nota")
            .eq("ano", ano)
            .order("mes")
            .order("id")
            .execute()
            .data
            or []
        )
        movimentacoes = (
            client.table("movimentacoes_mensais")
            .select("id, mes, conta_id, valor, nota, tipo")
            .eq("ano", ano)
            .order("mes")
            .order("id")
            .execute()
            .data
            or []
        )
        fixas = (
            client.table("despesas_fixas_cartao")
            .select("id, descricao, valor, dia, cat_id")
            .eq("ativa", 1)
            .eq("ano", ano)
            .order("dia")
            .execute()
            .data
            or []
        )
        metas = (
            client.table("metas")
            .select("id, descricao, valor, ano_meta, concluida")
            .lte("ano_criacao", ano)
            .or_(f"ano_meta.gte.{ano},ano_meta.is.null")
            .order("concluida")
            .order("ano_meta")
            .execute()
            .data
            or []
        )
        rendimentos_locais = (
            client.table("rendimentos_locais")
            .select("id, nome")
            .eq("ano", ano)
            .order("ordem")
            .order("id")
            .execute()
            .data
            or []
        )
        rendimentos_lancamentos = (
            client.table("rendimentos_lancamentos")
            .select("id, mes, local_id, tipo, valor, nota, ignorar_reflexo")
            .eq("ano", ano)
            .order("mes")
            .order("id")
            .execute()
            .data
            or []
        )
        exc_data = (
            client.table("fixas_excecoes")
            .select("mes, cat_id")
            .eq("ano", ano)
            .execute()
            .data
            or []
        )
        fixas_excecoes = {f"{r['cat_id']}_{r['mes']}": True for r in exc_data}

        return filtrar_busca_ano(
            termo,
            {
                "categorias": categorias,
                "despesas": despesas,
                "receitas": receitas,
                "contas": contas,
                "depositos": depositos,
                "movimentacoes": movimentacoes,
                "fixas": fixas,
                "metas": metas,
                "rendimentos_locais": rendimentos_locais,
                "rendimentos_lancamentos": rendimentos_lancamentos,
                "fixas_excecoes": fixas_excecoes,
            },
        )
