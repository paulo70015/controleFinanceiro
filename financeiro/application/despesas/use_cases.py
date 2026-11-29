from financeiro.domain.despesas.entities import Despesa, DespesaLote
from financeiro.domain.validacao import parse_valor_finito
from financeiro.infrastructure.fixas_utils import eh_soma_fixas


class DespesasUseCases:
    def __init__(self, repository, categorias_repository):
        self.repository = repository
        self.categorias_repository = categorias_repository

    def _categoria_permite_multiplos(self, categoria: str, ano: int) -> bool:
        fn = getattr(self.categorias_repository, "permite_multiplos_lancamentos", None)
        if not callable(fn):
            return True
        return bool(fn(categoria, ano))

    def _buscar_despesa_manual_existente(self, ano: int, mes: int, categoria: str) -> dict | None:
        get_detalhe = getattr(self.repository, "get_despesas_detalhe", None)
        if not callable(get_detalhe):
            return None
        for row in get_detalhe(ano=ano, mes=mes, categoria=categoria):
            if not eh_soma_fixas(row.get("nota")):
                return row
        return None

    def lancar(self, payload: dict) -> int:
        # NOTA: ausência de "valor" é tratada como 0 por design. O frontend
        # sempre envia o campo; o fallback evita 500.
        despesa = Despesa(
            ano=int(payload["ano"]),
            mes=int(payload["mes"]),
            categoria=payload["categoria"],
            valor=parse_valor_finito(payload.get("valor") or 0),
            nota=payload.get("nota", ""),
            ignorar_total=bool(payload.get("ignorar_total", False)),
        )

        # Regra de valor único: categorias sem `is_cartao`/`permite_multiplos`
        # aceitam apenas um lançamento manual por mês (upsert).
        if not self._categoria_permite_multiplos(despesa.categoria, despesa.ano):
            existente = self._buscar_despesa_manual_existente(
                despesa.ano, despesa.mes, despesa.categoria
            )
            if existente is not None:
                conta_id = None
                if not despesa.ignorar_total and despesa.valor > 0:
                    conta_id = self.categorias_repository.get_conta_vinculada(
                        despesa.categoria, despesa.ano
                    )
                self.repository.update_despesa_com_deposito(
                    despesa_id=existente["id"],
                    valor=despesa.valor,
                    nota=despesa.nota,
                    ignorar_total=despesa.ignorar_total,
                    conta_id=conta_id,
                    ano=despesa.ano,
                    mes=despesa.mes,
                    categoria=despesa.categoria,
                )
                return existente["id"]

        # Inserir despesa (repositório retorna ID)
        despesa_id = self.repository.add_despesa(despesa)

        # Aplicar regra de negócio de movimentação
        if not despesa.ignorar_total and despesa.valor > 0:
            # Buscar conta vinculada
            conta_id = self.categorias_repository.get_conta_vinculada(
                despesa.categoria, 
                despesa.ano
            )
            
            # Se categoria tem conta vinculada, registrar débito
            if conta_id:
                self.repository.add_deposito_vinculado_simples(
                    ano=despesa.ano,
                    mes=despesa.mes,
                    conta_id=conta_id,
                    valor=-despesa.valor,  # Débito (valor negativo)
                    nota=despesa.nota or despesa.categoria,
                    despesa_id=despesa_id,
                )
        
        return despesa_id

    def lancar_lote(self, payload: dict) -> list[int]:
        lote = DespesaLote(
            ano=int(payload["ano"]),
            categoria=payload["categoria"],
            valor_base=parse_valor_finito(payload.get("valor") or 0),
            acrescimo=parse_valor_finito(payload.get("acrescimo") or 0),
            nota=payload.get("nota", ""),
            ignorar_total=bool(payload.get("ignorar_total", False)),
        )
        meses = payload.get("meses", list(range(1, 13)))
        permite_multiplos = self._categoria_permite_multiplos(lote.categoria, lote.ano)
        
        # Buscar conta vinculada uma única vez (otimização)
        conta_id = None
        if not lote.ignorar_total:
            conta_id = self.categorias_repository.get_conta_vinculada(
                lote.categoria, 
                lote.ano
            )
        
        # Preparar dados para lote (e upsert nos meses já preenchidos quando valor único)
        despesas_data = []
        depositos_data = []
        ids_por_posicao: list[int | None] = [None] * len(meses)
        posicoes_insert: list[int] = []
        
        for i, mes in enumerate(meses):
            valor = round(lote.valor_base + (lote.acrescimo * i), 2)
            if not permite_multiplos:
                existente = self._buscar_despesa_manual_existente(lote.ano, mes, lote.categoria)
                if existente is not None:
                    self.repository.update_despesa_com_deposito(
                        despesa_id=existente["id"],
                        valor=valor,
                        nota=lote.nota,
                        ignorar_total=lote.ignorar_total,
                        conta_id=conta_id if valor > 0 else None,
                        ano=lote.ano,
                        mes=mes,
                        categoria=lote.categoria,
                    )
                    ids_por_posicao[i] = existente["id"]
                    continue

            insert_idx = len(despesas_data)
            posicoes_insert.append(i)
            despesas_data.append({
                'ano': lote.ano,
                'mes': mes,
                'categoria': lote.categoria,
                'valor': valor,
                'nota': lote.nota,
                'ignorar_total': lote.ignorar_total,
            })
            
            # Se tem conta vinculada e valor > 0, preparar depósito
            if conta_id and valor > 0:
                depositos_data.append({
                    'ano': lote.ano,
                    'mes': mes,
                    'conta_id': conta_id,
                    'valor': -valor,  # Débito
                    'nota': lote.nota or lote.categoria,
                    # Índice da despesa correspondente no lote de inserção (BUG-2).
                    'despesa_index': insert_idx,
                })
        
        # Delegar inserções novas ao repositório (transação atômica)
        if despesas_data:
            inserted_ids = self.repository.add_despesa_lote_com_depositos(despesas_data, depositos_data)
            for pos, new_id in zip(posicoes_insert, inserted_ids):
                ids_por_posicao[pos] = new_id
        return [d_id for d_id in ids_por_posicao if d_id is not None]

    def excluir(self, despesa_id: int) -> None:
        self.repository.delete_despesa(despesa_id)

    def detalhar(self, ano: int, mes: int, categoria: str) -> list[dict]:
        return self.repository.get_despesas_detalhe(ano=ano, mes=mes, categoria=categoria)

    def excluir_categoria_no_ano(self, ano: int, categoria: str) -> None:
        self.repository.delete_despesas_da_categoria_no_ano(ano=ano, categoria=categoria)

    def editar(self, despesa_id: int, payload: dict) -> None:
        # Buscar dados atuais da despesa primeiro: campos ausentes no payload
        # devem preservar os valores existentes, não zerá-los (BUG-3).
        despesa_info = self.repository.get_despesa_by_id(despesa_id)
        if not despesa_info:
            return

        valor_raw = payload.get("valor")
        valor = parse_valor_finito(
            valor_raw if valor_raw is not None else despesa_info["valor"]
        )
        nota = payload.get("nota", despesa_info["nota"])
        ignorar_total = bool(payload.get("ignorar_total", despesa_info["ignorar_total"]))
        mes = payload.get("mes")
        # BUG-11: a categoria enviada no payload deve ser honrada (antes era
        # silenciosamente ignorada, usando sempre a categoria original).
        categoria = payload.get("categoria") or despesa_info["categoria"]

        mes_destino = int(mes) if mes is not None else int(despesa_info["mes"])

        # Buscar conta vinculada (se aplicável) — da categoria de DESTINO
        conta_id = None
        if not ignorar_total and valor > 0:
            conta_id = self.categorias_repository.get_conta_vinculada(
                categoria,
                despesa_info['ano']
            )

        # Delegar ao repositório (transação atômica)
        self.repository.update_despesa_com_deposito(
            despesa_id=despesa_id,
            valor=valor,
            nota=nota,
            ignorar_total=ignorar_total,
            conta_id=conta_id,
            ano=despesa_info['ano'],
            mes=mes_destino,
            categoria=categoria,
        )
