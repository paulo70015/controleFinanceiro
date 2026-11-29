"""
Repositório de Admin - Supabase
Migrado de SQLite para PostgreSQL via Supabase
"""

from financeiro.domain.rendimentos.entities import (
    calcular_saldo_dezembro,
    montar_lancamento_saldo_anterior,
)
from financeiro.infrastructure.supabase.client import Client


class SupabaseAdminRepository:
    def __init__(self, client_factory):
        self.client_factory = client_factory

    def save_config(self, payload: dict) -> None:
        """Salva configurações (upsert)"""
        client: Client = self.client_factory()
        
        # "chave" e "valor" são nomes das colunas da tabela config, nunca chaves
        # de configuração reais. Ignorá-los evita gravar lixo quando o payload
        # chega no formato {chave: ..., valor: ...} (ex: travar/desbloquear ano).
        for chave, valor in payload.items():
            if chave in ("chave", "valor"):
                continue
            client.table("config").upsert({
                "chave": chave,
                "valor": str(valor)
            }, on_conflict="chave").execute()

    def duplicate_year(self, ano_origem: int, ano_destino: int) -> None:
        """Duplica todos os dados de um ano para outro"""
        client: Client = self.client_factory()

        # Garantir que o ano de destino existe na tabela `anos`
        client.table("anos").upsert({"ano": ano_destino}).execute()

        # Duplicar categorias e mapear IDs
        cat_map = {}
        cats_response = client.table("categorias") \
            .select("*") \
            .eq("ano", ano_origem) \
            .execute()
        
        cat_conta_map = {}
        for c in cats_response.data:
            new_cat_response = client.table("categorias").insert({
                "nome": c["nome"],
                "ordem": c["ordem"],
                "inclui_fixas": c["inclui_fixas"],
                "conta_vinculada_id": c["conta_vinculada_id"],
                "tooltip": c["tooltip"],
                "ano": ano_destino,
                "is_cartao": c.get("is_cartao", 0),
                "permite_multiplos": c.get("permite_multiplos", 1 if c.get("is_cartao") else 0),
            }).execute()
            cat_map[c["id"]] = new_cat_response.data[0]["id"]
            if c.get("conta_vinculada_id"):
                cat_conta_map[c["nome"]] = c["conta_vinculada_id"]
        
        # Duplicar fixas (remapear cat_id)
        fixas_response = client.table("despesas_fixas_cartao") \
            .select("*") \
            .eq("ano", ano_origem) \
            .execute()
        
        fixas_insert = []
        for f in fixas_response.data:
            new_cat_id = cat_map.get(f["cat_id"]) if f["cat_id"] else None
            fixas_insert.append({
                "descricao": f["descricao"],
                "valor": f["valor"],
                "dia": f["dia"],
                "cat_id": new_cat_id,
                "ativa": f["ativa"],
                "ano": ano_destino
            })
        
        if fixas_insert:
            client.table("despesas_fixas_cartao").insert(fixas_insert).execute()
        
        # Duplicar despesas (e depósitos vinculados em lote)
        desp_response = client.table("despesas") \
            .select("mes, categoria, valor, nota, ignorar_total") \
            .eq("ano", ano_origem) \
            .neq("nota", "Soma das Despesas Fixas\u200b") \
            .execute()
        
        if desp_response.data:
            desp_insert = [{
                "ano": ano_destino,
                "mes": r["mes"],
                "categoria": r["categoria"],
                "valor": r["valor"],
                "nota": r["nota"],
                "ignorar_total": r.get("ignorar_total", 0),
            } for r in desp_response.data]
            
            desp_res = client.table("despesas").insert(desp_insert).execute()
            inserted_desps = desp_res.data or []
            
            depositos_insert = [{
                "ano": ano_destino,
                "mes": d["mes"],
                "conta_id": cat_conta_map[d["categoria"]],
                "valor": -d["valor"],
                "nota": d["nota"],
                "despesa_id": d["id"],
            } for d in inserted_desps if d.get("categoria") in cat_conta_map and not d.get("ignorar_total") and (d.get("valor") or 0) > 0]
            
            if depositos_insert:
                client.table("depositos_conta").insert(depositos_insert).execute()
        
        # Duplicar receitas
        rec_response = client.table("receitas") \
            .select("mes, descricao, valor, nota") \
            .eq("ano", ano_origem) \
            .execute()
        
        receitas_insert = [{
            "ano": ano_destino,
            "mes": r["mes"],
            "descricao": r["descricao"],
            "valor": r["valor"],
            "nota": r["nota"]
        } for r in rec_response.data]
        
        if receitas_insert:
            client.table("receitas").insert(receitas_insert).execute()
        
        # Duplicar rendimentos - locais
        rend_locais_map = {}
        rend_locais_taxa = {}
        rend_locais_response = client.table("rendimentos_locais") \
            .select("id, nome, ordem, conta_vinculada_id, projecao_taxa") \
            .eq("ano", ano_origem) \
            .execute()
        
        for rl in rend_locais_response.data:
            new_local_response = client.table("rendimentos_locais").insert({
                "ano": ano_destino,
                "nome": rl["nome"],
                "ordem": rl["ordem"],
                "conta_vinculada_id": rl.get("conta_vinculada_id"),
                "projecao_taxa": rl.get("projecao_taxa"),
            }).execute()
            rend_locais_map[rl["id"]] = new_local_response.data[0]["id"]
            rend_locais_taxa[rl["id"]] = rl.get("projecao_taxa")
        
        # Rendimentos: transporta apenas o saldo acumulado de Dezembro do ano de
        # origem para Janeiro do ano de destino (meses seguintes ficam a cargo da projeção).
        rend_lanc_response = client.table("rendimentos_lancamentos") \
            .select("mes, local_id, tipo, valor, nota") \
            .eq("ano", ano_origem) \
            .execute()
        
        lancs_por_local = {}
        for rl in rend_lanc_response.data or []:
            lancs_por_local.setdefault(rl["local_id"], []).append(rl)

        rend_lanc_insert = []
        for old_local_id, novo_local_id in rend_locais_map.items():
            saldo_dez = calcular_saldo_dezembro(
                lancs_por_local.get(old_local_id, []),
                rend_locais_taxa.get(old_local_id),
            )
            lanc_jan = montar_lancamento_saldo_anterior(
                ano_origem=ano_origem,
                ano_destino=ano_destino,
                local_id_destino=novo_local_id,
                saldo_dezembro=saldo_dez,
            )
            if lanc_jan is not None:
                rend_lanc_insert.append({
                    "ano": lanc_jan.ano,
                    "mes": lanc_jan.mes,
                    "local_id": lanc_jan.local_id,
                    "tipo": lanc_jan.tipo,
                    "valor": lanc_jan.valor,
                    "nota": lanc_jan.nota,
                    "ignorar_reflexo": bool(lanc_jan.ignorar_reflexo),
                })
        
        if rend_lanc_insert:
            client.table("rendimentos_lancamentos").insert(rend_lanc_insert).execute()

    def create_year(self, ano: int) -> None:
        """Registra um ano na tabela `anos` sem duplicar dados."""
        client: Client = self.client_factory()
        client.table("anos").upsert({"ano": ano}).execute()

    def year_has_data(self, ano: int) -> bool:
        """Verifica se um ano tem dados — fonte única: tabela `anos`."""
        client: Client = self.client_factory()
        response = client.table("anos").select("ano").eq("ano", ano).limit(1).execute()
        return len(response.data) > 0

    def delete_year(self, ano: int) -> None:
        """Remove o ano e TODOS os dados vinculados via ON DELETE CASCADE."""
        client: Client = self.client_factory()
        client.table("anos").delete().eq("ano", ano).execute()
