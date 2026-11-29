from financeiro.domain.rendimentos.entities import (
    calcular_saldo_dezembro,
    montar_lancamento_saldo_anterior,
)


class SQLiteAdminRepository:
    def __init__(self, connection_factory):
        self.connection_factory = connection_factory

    def save_config(self, payload: dict) -> None:
        conn = self.connection_factory(auto_sync=True)
        # "chave" e "valor" são nomes das colunas da tabela config, nunca chaves
        # de configuração reais. Ignorá-los evita gravar lixo quando o payload
        # chega no formato {chave: ..., valor: ...} (ex: travar/desbloquear ano).
        for chave, valor in payload.items():
            if chave in ("chave", "valor"):
                continue
            conn.execute(
                "INSERT INTO config(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                (chave, str(valor)),
            )
        conn.commit()
        conn.close()

    def duplicate_year(self, ano_origem: int, ano_destino: int) -> None:
        conn = self.connection_factory(auto_sync=True)
        # Garantir que o ano de destino existe na tabela `anos`
        conn.execute("INSERT OR IGNORE INTO anos(ano) VALUES(?)", (ano_destino,))
        cat_map = {}
        cats = conn.execute("SELECT * FROM categorias WHERE ano=?", (ano_origem,)).fetchall()
        for c in cats:
            is_cartao = c["is_cartao"] if "is_cartao" in c.keys() else 0
            permite_multiplos = c["permite_multiplos"] if "permite_multiplos" in c.keys() else (1 if is_cartao else 0)
            cur = conn.execute(
                "INSERT INTO categorias(nome,ordem,inclui_fixas,conta_vinculada_id,tooltip,ano,is_cartao,permite_multiplos) VALUES(?,?,?,?,?,?,?,?)",
                (c["nome"], c["ordem"], c["inclui_fixas"], c["conta_vinculada_id"], c["tooltip"], ano_destino, is_cartao, permite_multiplos),
            )
            cat_map[c["id"]] = cur.lastrowid

        fixas = conn.execute("SELECT * FROM despesas_fixas_cartao WHERE ano=?", (ano_origem,)).fetchall()
        for f in fixas:
            new_cat_id = cat_map.get(f["cat_id"]) if f["cat_id"] else None
            conn.execute(
                "INSERT INTO despesas_fixas_cartao(descricao,valor,dia,cat_id,ativa,ano) VALUES(?,?,?,?,?,?)",
                (f["descricao"], f["valor"], f["dia"], new_cat_id, f["ativa"], ano_destino),
            )

        desp = conn.execute(
            "SELECT mes,categoria,valor,nota,ignorar_total FROM despesas WHERE ano=? AND nota != 'Soma das Despesas Fixas\u200b'",
            (ano_origem,),
        ).fetchall()
        for r in desp:
            ignorar_total = r["ignorar_total"] if "ignorar_total" in r.keys() else 0
            cur = conn.execute(
                "INSERT INTO despesas(ano,mes,categoria,valor,nota,ignorar_total) VALUES(?,?,?,?,?,?)",
                (ano_destino, r["mes"], r["categoria"], r["valor"], r["nota"], ignorar_total),
            )
            cat = conn.execute(
                "SELECT conta_vinculada_id FROM categorias WHERE nome=? AND ano=?",
                (r["categoria"], ano_destino),
            ).fetchone()
            if cat and cat["conta_vinculada_id"] and not ignorar_total and r["valor"] > 0:
                conn.execute(
                    "INSERT INTO depositos_conta(ano,mes,conta_id,valor,nota,despesa_id) VALUES(?,?,?,?,?,?)",
                    (ano_destino, r["mes"], cat["conta_vinculada_id"], -r["valor"], r["nota"], cur.lastrowid),
                )

        rec = conn.execute("SELECT mes,descricao,valor,nota FROM receitas WHERE ano=?", (ano_origem,)).fetchall()
        for r in rec:
            conn.execute(
                "INSERT INTO receitas(ano,mes,descricao,valor,nota) VALUES(?,?,?,?,?)",
                (ano_destino, r["mes"], r["descricao"], r["valor"], r["nota"]),
            )

        rend_locais_map = {}
        rend_locais_taxa = {}
        rend_locais = conn.execute(
            "SELECT id,nome,ordem,conta_vinculada_id,projecao_taxa FROM rendimentos_locais WHERE ano=?",
            (ano_origem,),
        ).fetchall()
        for rl in rend_locais:
            projecao_taxa = rl["projecao_taxa"] if "projecao_taxa" in rl.keys() else None
            cur = conn.execute(
                "INSERT INTO rendimentos_locais(ano,nome,ordem,conta_vinculada_id,projecao_taxa) VALUES(?,?,?,?,?)",
                (ano_destino, rl["nome"], rl["ordem"], rl["conta_vinculada_id"], projecao_taxa),
            )
            rend_locais_map[rl["id"]] = cur.lastrowid
            rend_locais_taxa[rl["id"]] = projecao_taxa

        # Rendimentos: transporta apenas o saldo acumulado de Dezembro do ano de
        # origem para Janeiro do ano de destino (meses seguintes ficam a cargo da projeção).
        rend_lanc = conn.execute(
            "SELECT mes,local_id,tipo,valor,nota FROM rendimentos_lancamentos WHERE ano=?",
            (ano_origem,),
        ).fetchall()
        lancs_por_local = {}
        for rl in rend_lanc:
            lancs_por_local.setdefault(rl["local_id"], []).append(dict(rl))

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
                conn.execute(
                    "INSERT INTO rendimentos_lancamentos(ano,mes,local_id,tipo,valor,nota,ignorar_reflexo) VALUES(?,?,?,?,?,?,?)",
                    (
                        lanc_jan.ano,
                        lanc_jan.mes,
                        lanc_jan.local_id,
                        lanc_jan.tipo,
                        lanc_jan.valor,
                        lanc_jan.nota,
                        bool(lanc_jan.ignorar_reflexo),
                    ),
                )
        conn.commit()
        conn.close()

    def create_year(self, ano: int) -> None:
        """Registra um ano na tabela `anos` sem duplicar dados."""
        conn = self.connection_factory(auto_sync=True)
        conn.execute("INSERT OR IGNORE INTO anos(ano) VALUES(?)", (ano,))
        conn.commit()
        conn.close()

    def year_has_data(self, ano: int) -> bool:
        conn = self.connection_factory()
        try:
            row = conn.execute("SELECT 1 FROM anos WHERE ano=? LIMIT 1", (ano,)).fetchone()
            return row is not None
        finally:
            conn.close()

    def delete_year(self, ano: int) -> None:
        """Remove o ano e TODOS os dados vinculados via ON DELETE CASCADE."""
        conn = self.connection_factory(auto_sync=True)
        conn.execute("DELETE FROM anos WHERE ano=?", (ano,))
        conn.commit()
        conn.close()
