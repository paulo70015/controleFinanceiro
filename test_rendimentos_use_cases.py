import pytest

from financeiro.application.rendimentos.use_cases import RendimentosUseCases


class _RendimentosRepositoryFake:
    def __init__(self, locais: dict | None = None):
        self.lancamentos = []
        self.locais = locais or {}
        self._lancamentos_by_id = {}

    def add_lancamento(self, lancamento):
        self.lancamentos.append(lancamento)
        lanc_id = len(self.lancamentos)
        self._lancamentos_by_id[lanc_id] = {
            "id": lanc_id,
            "ano": lancamento.ano,
            "mes": lancamento.mes,
            "local_id": lancamento.local_id,
            "tipo": lancamento.tipo,
            "valor": lancamento.valor,
            "nota": lancamento.nota,
            "ignorar_reflexo": bool(getattr(lancamento, "ignorar_reflexo", False)),
        }
        return lanc_id

    def get_local_by_id(self, local_id):
        return self.locais.get(local_id)

    def get_local_by_nome_ano(self, ano, nome):
        for local in self.locais.values():
            if local.get("ano") == ano and local.get("nome") == nome:
                return local
        return None

    def update_projecao_taxa(self, local_id, taxa):
        if local_id in self.locais:
            self.locais[local_id]["projecao_taxa"] = taxa

    def update_local(self, local_id, nome, conta_vinculada_id=None):
        if local_id in self.locais:
            self.locais[local_id].update({
                "nome": nome,
                "conta_vinculada_id": conta_vinculada_id,
            })

    def get_lancamento_by_id(self, lancamento_id):
        return self._lancamentos_by_id.get(lancamento_id)

    def get_lancamentos_local_ano(self, ano, local_id):
        return [
            dict(l)
            for l in self._lancamentos_by_id.values()
            if l["ano"] == ano and l["local_id"] == local_id
        ]

    def get_lancamentos_local(self, local_id):
        return [
            dict(l)
            for l in self._lancamentos_by_id.values()
            if l["local_id"] == local_id
        ]

    def delete_lancamento(self, lancamento_id):
        self._lancamentos_by_id.pop(lancamento_id, None)

    def delete_lancamentos_local_ano(self, ano, local_id):
        for lanc_id in [
            i for i, l in self._lancamentos_by_id.items()
            if l["ano"] == ano and l["local_id"] == local_id
        ]:
            self._lancamentos_by_id.pop(lanc_id, None)

    def delete_local(self, local_id):
        for lanc_id in [
            i for i, l in self._lancamentos_by_id.items()
            if l["local_id"] == local_id
        ]:
            self._lancamentos_by_id.pop(lanc_id, None)
        self.locais.pop(local_id, None)

    def update_lancamento(self, lancamento_id, tipo, valor, nota, ignorar_reflexo=False):
        if lancamento_id in self._lancamentos_by_id:
            self._lancamentos_by_id[lancamento_id].update({
                "tipo": tipo,
                "valor": valor,
                "nota": nota,
                "ignorar_reflexo": bool(ignorar_reflexo),
            })


def test_lancar_rendimento_negativo():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    lancamento_id = use_cases.lancar({
        "ano": 2026,
        "mes": 3,
        "local_id": 1,
        "tipo": "rendimento",
        "valor": -25.50,
        "nota": "Rendimento negativo",
    })

    assert lancamento_id == 1
    assert repository.lancamentos[0].tipo == "rendimento"
    assert repository.lancamentos[0].valor == -25.50


def test_aporte_negativo_vira_saque():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    use_cases.lancar({
        "ano": 2026,
        "mes": 8,
        "local_id": 13,
        "tipo": "aporte",
        "valor": -750,
        "nota": "",
    })

    lanc = repository.lancamentos[0]
    assert lanc.tipo == "saque"
    assert lanc.valor == 750


def test_saque_negativo_normaliza_para_positivo():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    use_cases.lancar({
        "ano": 2026,
        "mes": 8,
        "local_id": 13,
        "tipo": "saque",
        "valor": -2700,
        "nota": "",
    })

    lanc = repository.lancamentos[0]
    assert lanc.tipo == "saque"
    assert lanc.valor == 2700


def test_saque_zero_rejeitado():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    with pytest.raises(ValueError, match="Saque deve ter valor diferente de zero"):
        use_cases.lancar({
            "ano": 2026,
            "mes": 8,
            "local_id": 13,
            "tipo": "saque",
            "valor": 0,
            "nota": "sem valor",
        })


def test_editar_lancamento_tambem_normaliza_sinais():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 8, "local_id": 13,
        "tipo": "aporte", "valor": 100, "nota": "",
    })
    use_cases.editar_lancamento(lanc_id, {"tipo": "aporte", "valor": -50, "nota": ""})

    lanc = repository._lancamentos_by_id[lanc_id]
    assert lanc["tipo"] == "saque"
    assert lanc["valor"] == 50


def test_criar_local_aceita_conta_vinculada_id():
    captured = {}

    class _Repo:
        def add_local(self, local):
            captured["local"] = local
            return 99

    use_cases = RendimentosUseCases(_Repo())
    rid = use_cases.criar_local({"ano": 2026, "nome": "X", "conta_vinculada_id": 5})

    assert rid == 99
    assert captured["local"].conta_vinculada_id == 5


def test_editar_local_normaliza_conta_vazia_para_none():
    captured = {}

    class _Repo:
        def get_local_by_id(self, local_id):
            return None

        def update_local(self, local_id, nome, conta_vinculada_id=None):
            captured["args"] = (local_id, nome, conta_vinculada_id)

    use_cases = RendimentosUseCases(_Repo())
    use_cases.editar_local(1, {"nome": "X", "conta_vinculada_id": ""})
    assert captured["args"] == (1, "X", None)


# ---------------------------------------------------------------------------
# Reflexo automático na conta vinculada
# ---------------------------------------------------------------------------


class _ContasRepositoryFake:
    def __init__(self):
        self.movimentacoes = {}  # lancamento_id -> dict

    def save_movimentacao_reflexo(self, lancamento_id, movimentacao):
        self.movimentacoes[lancamento_id] = {
            "ano": movimentacao.ano,
            "mes": movimentacao.mes,
            "conta_id": movimentacao.conta_id,
            "valor": movimentacao.valor,
            "nota": movimentacao.nota,
            "tipo": movimentacao.tipo,
        }
        return lancamento_id

    def delete_movimentacao_reflexo(self, lancamento_id):
        self.movimentacoes.pop(lancamento_id, None)


def _use_cases_com_reflexo(locais=None):
    repo = _RendimentosRepositoryFake(
        locais=locais
        or {
            1: {"id": 1, "ano": 2026, "nome": "CDB", "conta_vinculada_id": 7},
            2: {"id": 2, "ano": 2026, "nome": "Sem conta", "conta_vinculada_id": None},
        }
    )
    contas = _ContasRepositoryFake()
    return RendimentosUseCases(repo, contas_repository=contas), repo, contas


def test_aporte_reflete_como_credito_na_conta_vinculada():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 500, "nota": "",
    })

    mov = contas.movimentacoes[lanc_id]
    assert mov["conta_id"] == 7
    assert mov["valor"] == 500
    assert mov["mes"] == 3
    assert mov["tipo"] == "aporte"
    assert mov["nota"] == "Aporte em CDB"


def test_rendimento_reflete_como_credito_no_mesmo_mes():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "rendimento", "valor": 125.50, "nota": "",
    })

    mov = contas.movimentacoes[lanc_id]
    assert mov["conta_id"] == 7
    assert mov["valor"] == 125.50
    assert mov["mes"] == 3
    assert mov["tipo"] == "rendimento"
    assert mov["nota"] == "Rendimento de CDB"


def test_saque_reflete_como_debito_na_conta_vinculada():
    """Saque/resgate gera débito (-valor) na conta vinculada para compensar aportes."""
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 5, "local_id": 1,
        "tipo": "saque", "valor": 2700, "nota": "",
    })

    assert lanc_id in contas.movimentacoes
    mov = contas.movimentacoes[lanc_id]
    assert mov["valor"] == -2700
    assert mov["mes"] == 5
    assert mov["tipo"] == "saque"
    assert mov["nota"] == "Saque de CDB"


def test_lancamento_com_ignorar_reflexo_nao_reflete_na_conta():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 5, "local_id": 1,
        "tipo": "saque", "valor": 1200, "nota": "",
        "ignorar_reflexo": True,
    })

    assert lanc_id not in contas.movimentacoes
    assert repo.get_lancamento_by_id(lanc_id)["ignorar_reflexo"] is True


def test_editar_lancamento_alternando_ignorar_reflexo_cria_e_remove_movimentacao():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 6, "local_id": 1,
        "tipo": "saque", "valor": 500, "nota": "",
    })
    assert contas.movimentacoes[lanc_id]["valor"] == -500

    use_cases.editar_lancamento(lanc_id, {
        "tipo": "saque", "valor": 500, "nota": "", "ignorar_reflexo": True,
    })
    assert lanc_id not in contas.movimentacoes

    use_cases.editar_lancamento(lanc_id, {
        "tipo": "saque", "valor": 500, "nota": "", "ignorar_reflexo": False,
    })
    assert contas.movimentacoes[lanc_id]["valor"] == -500


def test_lancar_lote_com_ignorar_reflexo_nao_reflete():
    use_cases, repo, contas = _use_cases_com_reflexo()

    use_cases.lancar_lote({
        "ano": 2026, "local_id": 1, "mes_inicio": 10,
        "tipo": "aporte", "valor": 300, "nota": "",
        "ignorar_reflexo": True,
    })

    assert contas.movimentacoes == {}


def test_local_sem_conta_vinculada_nao_reflete():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 2,
        "tipo": "aporte", "valor": 500, "nota": "",
    })

    assert lanc_id not in contas.movimentacoes


def test_projecao_nao_reflete_na_conta():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "rendimento", "valor": 999, "nota": "Projeção",
    })

    assert lanc_id not in contas.movimentacoes


def test_editar_lancamento_atualiza_reflexo():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 500, "nota": "",
    })
    use_cases.editar_lancamento(lanc_id, {
        "tipo": "rendimento", "valor": 50, "nota": "",
    })

    mov = contas.movimentacoes[lanc_id]
    assert mov["valor"] == 50
    assert mov["tipo"] == "rendimento"
    assert mov["nota"] == "Rendimento de CDB"


def test_editar_lancamento_para_projecao_remove_reflexo():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "rendimento", "valor": 50, "nota": "",
    })
    use_cases.editar_lancamento(lanc_id, {
        "tipo": "rendimento", "valor": 50, "nota": "Projeção",
    })

    assert lanc_id not in contas.movimentacoes


def test_excluir_lancamento_remove_reflexo():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 500, "nota": "",
    })
    assert lanc_id in contas.movimentacoes

    use_cases.excluir_lancamento(lanc_id)
    assert lanc_id not in contas.movimentacoes


def test_lancar_lote_reflete_cada_mes():
    use_cases, repo, contas = _use_cases_com_reflexo()

    use_cases.lancar_lote({
        "ano": 2026, "local_id": 1, "mes_inicio": 3,
        "tipo": "aporte", "valor": 100, "nota": "",
    })

    assert len(contas.movimentacoes) == 10  # meses 3..12
    for lanc_id, mov in contas.movimentacoes.items():
        assert mov["valor"] == 100
        assert mov["tipo"] == "aporte"


def test_excluir_lancamentos_local_ano_remove_reflexos():
    use_cases, repo, contas = _use_cases_com_reflexo()

    use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 100, "nota": "",
    })
    use_cases.lancar({
        "ano": 2026, "mes": 4, "local_id": 1,
        "tipo": "rendimento", "valor": 10, "nota": "",
    })
    assert len(contas.movimentacoes) == 2

    use_cases.excluir_lancamentos_local_ano(ano=2026, local_id=1)
    assert contas.movimentacoes == {}


def test_excluir_local_remove_reflexos():
    use_cases, repo, contas = _use_cases_com_reflexo()

    use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 100, "nota": "",
    })
    assert len(contas.movimentacoes) == 1

    use_cases.excluir_local(1)
    assert contas.movimentacoes == {}


def test_trocar_conta_do_local_repropaga_reflexos():
    repo = _RendimentosRepositoryFake(
        locais={
            1: {"id": 1, "ano": 2026, "nome": "CDB", "conta_vinculada_id": 7},
        }
    )
    contas = _ContasRepositoryFake()
    use_cases = RendimentosUseCases(repo, contas_repository=contas)

    use_cases.lancar({
        "ano": 2026, "mes": 3, "local_id": 1,
        "tipo": "aporte", "valor": 100, "nota": "",
    })
    assert contas.movimentacoes[1]["conta_id"] == 7

    repo.locais[1]["conta_vinculada_id"] = 9
    use_cases.editar_local(1, {"nome": "CDB", "conta_vinculada_id": 9})

    assert contas.movimentacoes[1]["conta_id"] == 9
    assert contas.movimentacoes[1]["valor"] == 100


def test_aporte_negativo_vira_saque_e_reflete_como_debito():
    use_cases, repo, contas = _use_cases_com_reflexo()

    lanc_id = use_cases.lancar({
        "ano": 2026, "mes": 8, "local_id": 1,
        "tipo": "aporte", "valor": -750, "nota": "",
    })

    lanc = repo.lancamentos[0]
    assert lanc.tipo == "saque"
    assert lanc.valor == 750
    assert contas.movimentacoes[lanc_id]["valor"] == -750
    assert contas.movimentacoes[lanc_id]["tipo"] == "saque"


# ============================================================================
# REGRESSÃO — bugs da caçada (BUG-6, BUG-7, BUG-9, BUG-10, BUG-16)
# ============================================================================

def test_bug6_lote_rejeita_mes_inicio_invalido():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    for mes_inicio in (0, -1, 13):
        with pytest.raises(ValueError, match="mes_inicio"):
            use_cases.lancar_lote({
                "ano": 2026, "local_id": 1, "tipo": "aporte",
                "valor": 100, "nota": "", "mes_inicio": mes_inicio,
            })
    assert repository.lancamentos == []


def test_bug7_nan_inf_rejeitados():
    repository = _RendimentosRepositoryFake()
    use_cases = RendimentosUseCases(repository)

    for valor in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finito"):
            use_cases.lancar({
                "ano": 2026, "mes": 3, "local_id": 1,
                "tipo": "aporte", "valor": valor, "nota": "",
            })
    assert repository.lancamentos == []


def test_bug9_excluir_local_remove_reflexos_de_todos_os_anos():
    repo = _RendimentosRepositoryFake(
        locais={1: {"id": 1, "ano": 2026, "nome": "CDB", "conta_vinculada_id": 7}}
    )
    contas = _ContasRepositoryFake()
    use_cases = RendimentosUseCases(repo, contas_repository=contas)

    # Lançamentos do mesmo local em anos diferentes
    use_cases.lancar({"ano": 2026, "mes": 3, "local_id": 1, "tipo": "aporte", "valor": 100, "nota": ""})
    use_cases.lancar({"ano": 2027, "mes": 3, "local_id": 1, "tipo": "aporte", "valor": 50, "nota": ""})
    assert len(contas.movimentacoes) == 2

    use_cases.excluir_local(1)
    assert contas.movimentacoes == {}, "Reflexos de TODOS os anos deveriam ser removidos"


def test_bug10_rollback_compensatorio_quando_reflexo_falha():
    class _RepoFalhaReflexo(_RendimentosRepositoryFake):
        pass

    class _ContasFalha:
        def save_movimentacao_reflexo(self, lancamento_id, movimentacao):
            raise RuntimeError("falha no reflexo")

        def delete_movimentacao_reflexo(self, lancamento_id):
            pass

    repo = _RepoFalhaReflexo(
        locais={1: {"id": 1, "ano": 2026, "nome": "CDB", "conta_vinculada_id": 7}}
    )
    use_cases = RendimentosUseCases(repo, contas_repository=_ContasFalha())

    with pytest.raises(RuntimeError):
        use_cases.lancar({"ano": 2026, "mes": 3, "local_id": 1, "tipo": "aporte", "valor": 100, "nota": ""})

    assert repo._lancamentos_by_id == {}, "Lançamento deveria ser removido no rollback compensatório"


def test_bug16_reorder_rejeita_locais_de_anos_diferentes():
    repo = _RendimentosRepositoryFake(
        locais={
            1: {"id": 1, "ano": 2026, "nome": "A", "conta_vinculada_id": None},
            2: {"id": 2, "ano": 2027, "nome": "B", "conta_vinculada_id": None},
        }
    )
    use_cases = RendimentosUseCases(repo)

    with pytest.raises(ValueError, match="mesmo ano"):
        use_cases.reordenar_locais({"ordem_ids": [1, 2]})


# ============================================================================
# TRANSPORTE DE SALDO DEZEMBRO -> JANEIRO E SINCRONIZAÇÃO ENTRE ANOS
# ============================================================================


def test_calcular_saldo_dezembro_com_projecao_e_excecoes():
    from financeiro.domain.rendimentos.entities import (
        calcular_saldo_dezembro,
        montar_lancamento_saldo_anterior,
        nota_saldo_anterior,
    )

    # Aporte 1000 em Jan, rendimento real 50 em Jan, saque 50 em Fev,
    # projeção cancelada em Mar, restante (Abr..Dez = 9 meses) projetado a 1%
    lancs = [
        {"mes": 1, "tipo": "aporte", "valor": 1000.0, "nota": ""},
        {"mes": 1, "tipo": "rendimento", "valor": 50.0, "nota": ""},
        {"mes": 1, "tipo": "rendimento", "valor": 999.0, "nota": "Projeção"},  # legado ignorado
        {"mes": 2, "tipo": "saque", "valor": 50.0, "nota": ""},
        # Fev sem rendimento real -> saldo antes = 1000, projeta 1% = 10 -> 1010
        {"mes": 3, "tipo": "rendimento", "valor": 0.0, "nota": "Projeção cancelada"},
        # Mar cancelada -> continua 1010
    ]
    esperado = 1010.0
    for _ in range(4, 13):
        esperado = round(esperado + round(esperado * 0.01, 2), 2)

    saldo = calcular_saldo_dezembro(lancs, projecao_taxa=1.0)
    assert saldo == esperado

    lanc_jan = montar_lancamento_saldo_anterior(2026, 2027, 99, saldo)
    assert lanc_jan is not None
    assert lanc_jan.ano == 2027
    assert lanc_jan.mes == 1
    assert lanc_jan.local_id == 99
    assert lanc_jan.tipo == "aporte"
    assert lanc_jan.valor == esperado
    assert lanc_jan.nota == nota_saldo_anterior(2026)
    assert lanc_jan.ignorar_reflexo is True

    assert montar_lancamento_saldo_anterior(2026, 2027, 99, 0.0) is None
    lanc_neg = montar_lancamento_saldo_anterior(2026, 2027, 99, -150.25)
    assert lanc_neg is not None
    assert lanc_neg.tipo == "saque"
    assert lanc_neg.valor == 150.25
    assert lanc_neg.ignorar_reflexo is True


def test_sincronizar_alteracao_dezembro_reflete_em_janeiro_e_cascata():
    from financeiro.domain.rendimentos.entities import (
        calcular_saldo_dezembro,
        nota_saldo_anterior,
    )

    repo = _RendimentosRepositoryFake(
        locais={
            1: {"id": 1, "ano": 2026, "nome": "CDB", "conta_vinculada_id": 7, "projecao_taxa": 1.0},
            2: {"id": 2, "ano": 2027, "nome": "CDB", "conta_vinculada_id": 7, "projecao_taxa": 1.0},
            3: {"id": 3, "ano": 2028, "nome": "CDB", "conta_vinculada_id": 7, "projecao_taxa": 1.0},
        }
    )
    contas = _ContasRepositoryFake()
    use_cases = RendimentosUseCases(repo, contas_repository=contas)

    # Aporte em Jan/2026 (locais 2027 e 2028 ainda vazios) -> cria transporte em cascata
    use_cases.lancar({"ano": 2026, "mes": 1, "local_id": 1, "tipo": "aporte", "valor": 10000.0, "nota": ""})

    saldo_dez_2026 = calcular_saldo_dezembro(repo.get_lancamentos_local_ano(2026, 1), 1.0)
    lancs_2027 = repo.get_lancamentos_local_ano(2027, 2)
    assert len(lancs_2027) == 1
    assert lancs_2027[0]["mes"] == 1
    assert lancs_2027[0]["tipo"] == "aporte"
    assert lancs_2027[0]["valor"] == saldo_dez_2026
    assert lancs_2027[0]["nota"] == nota_saldo_anterior(2026)
    assert lancs_2027[0]["ignorar_reflexo"] is True

    saldo_dez_2027 = calcular_saldo_dezembro(lancs_2027, 1.0)
    lancs_2028 = repo.get_lancamentos_local_ano(2028, 3)
    assert len(lancs_2028) == 1
    assert lancs_2028[0]["valor"] == saldo_dez_2027
    assert lancs_2028[0]["nota"] == nota_saldo_anterior(2027)
    # Transporte não pode gerar movimentação refletida na conta vinculada
    assert lancs_2027[0]["id"] not in contas.movimentacoes
    assert lancs_2028[0]["id"] not in contas.movimentacoes

    # Agora lança rendimento real em Dez/2026 (alterando o valor de dezembro em aberto)
    lanc_dez_id = use_cases.lancar(
        {"ano": 2026, "mes": 12, "local_id": 1, "tipo": "rendimento", "valor": 500.0, "nota": ""}
    )
    novo_saldo_dez_2026 = calcular_saldo_dezembro(repo.get_lancamentos_local_ano(2026, 1), 1.0)
    assert novo_saldo_dez_2026 != saldo_dez_2026
    assert repo.get_lancamentos_local_ano(2027, 2)[0]["valor"] == novo_saldo_dez_2026

    novo_saldo_dez_2027 = calcular_saldo_dezembro(repo.get_lancamentos_local_ano(2027, 2), 1.0)
    assert repo.get_lancamentos_local_ano(2028, 3)[0]["valor"] == novo_saldo_dez_2027

    # Editar o rendimento de Dez/2026 também atualiza 2027 e 2028
    use_cases.editar_lancamento(lanc_dez_id, {"tipo": "rendimento", "valor": 800.0, "nota": ""})
    saldo_pos_edit = calcular_saldo_dezembro(repo.get_lancamentos_local_ano(2026, 1), 1.0)
    assert repo.get_lancamentos_local_ano(2027, 2)[0]["valor"] == saldo_pos_edit

    # Alterar taxa de projeção em 2026 também atualiza 2027
    use_cases.definir_projecao({"local_id": 1, "taxa": 2.0})
    saldo_pos_taxa = calcular_saldo_dezembro(repo.get_lancamentos_local_ano(2026, 1), 2.0)
    assert repo.get_lancamentos_local_ano(2027, 2)[0]["valor"] == saldo_pos_taxa

    # Excluir todos os lançamentos de 2026 zera Dez/2026 e remove o transporte de 2027 e 2028
    use_cases.excluir_lancamentos_local_ano(2026, 1)
    assert repo.get_lancamentos_local_ano(2027, 2) == []
    assert repo.get_lancamentos_local_ano(2028, 3) == []


def test_sincronizar_nao_contamina_ano_seguinte_legado_com_lancamentos_proprios():
    repo = _RendimentosRepositoryFake(
        locais={
            1: {"id": 1, "ano": 2026, "nome": "Tesouro", "conta_vinculada_id": None, "projecao_taxa": None},
            2: {"id": 2, "ano": 2027, "nome": "Tesouro", "conta_vinculada_id": None, "projecao_taxa": None},
        }
    )
    use_cases = RendimentosUseCases(repo)

    # 2027 já possui lançamento manual próprio (sem nota "Saldo de Dez/2026")
    use_cases.lancar({"ano": 2027, "mes": 1, "local_id": 2, "tipo": "aporte", "valor": 5000.0, "nota": ""})
    # Alteração em 2026 não deve duplicar aporte em 2027
    use_cases.lancar({"ano": 2026, "mes": 12, "local_id": 1, "tipo": "aporte", "valor": 3000.0, "nota": ""})

    lancs_2027 = repo.get_lancamentos_local_ano(2027, 2)
    assert len(lancs_2027) == 1
    assert lancs_2027[0]["valor"] == 5000.0


def test_supabase_duplicate_year_transporta_apenas_saldo_dezembro():
    from financeiro.domain.rendimentos.entities import calcular_saldo_dezembro, nota_saldo_anterior
    from financeiro.infrastructure.supabase.admin_repository import SupabaseAdminRepository

    tabelas = {
        "anos": [{"ano": 2026}],
        "categorias": [],
        "despesas_fixas_cartao": [],
        "despesas": [],
        "depositos_conta": [],
        "receitas": [],
        "rendimentos_locais": [
            {"id": 10, "ano": 2026, "nome": "CDB", "ordem": 1, "conta_vinculada_id": 3, "projecao_taxa": 1.0},
            {"id": 11, "ano": 2026, "nome": "Zerado", "ordem": 2, "conta_vinculada_id": None, "projecao_taxa": 1.0},
        ],
        "rendimentos_lancamentos": [
            {"id": 1, "ano": 2026, "mes": 1, "local_id": 10, "tipo": "aporte", "valor": 1000.0, "nota": "", "ignorar_reflexo": False},
            {"id": 2, "ano": 2026, "mes": 2, "local_id": 10, "tipo": "rendimento", "valor": 50.0, "nota": "", "ignorar_reflexo": False},
        ],
    }
    next_id = {"rendimentos_locais": 100, "rendimentos_lancamentos": 1000}

    class _Resp:
        def __init__(self, data):
            self.data = data

    class _Query:
        def __init__(self, nome):
            self.nome = nome
            self.filters = []
            self.op = "select"
            self.payload = None

        def select(self, *_args, **_kwargs):
            self.op = "select"
            return self

        def eq(self, col, val):
            self.filters.append(("eq", col, val))
            return self

        def neq(self, col, val):
            self.filters.append(("neq", col, val))
            return self

        def insert(self, payload):
            self.op = "insert"
            self.payload = payload
            return self

        def upsert(self, payload, **_kwargs):
            self.op = "upsert"
            self.payload = payload
            return self

        def execute(self):
            rows = tabelas[self.nome]
            if self.op == "select":
                out = []
                for r in rows:
                    ok = True
                    for kind, col, val in self.filters:
                        if kind == "eq" and r.get(col) != val:
                            ok = False
                        elif kind == "neq" and r.get(col) == val:
                            ok = False
                    if ok:
                        out.append(dict(r))
                return _Resp(out)
            if self.op == "upsert":
                items = self.payload if isinstance(self.payload, list) else [self.payload]
                for it in items:
                    if it not in rows:
                        rows.append(dict(it))
                return _Resp(items)
            if self.op == "insert":
                items = self.payload if isinstance(self.payload, list) else [self.payload]
                inserted = []
                for it in items:
                    rec = dict(it)
                    if self.nome in next_id and "id" not in rec:
                        next_id[self.nome] += 1
                        rec["id"] = next_id[self.nome]
                    rows.append(rec)
                    inserted.append(rec)
                return _Resp(inserted)
            return _Resp([])

    class _ClientFake:
        def table(self, nome):
            return _Query(nome)

    admin_repo = SupabaseAdminRepository(lambda: _ClientFake())
    admin_repo.duplicate_year(2026, 2027)

    locais_2027 = [r for r in tabelas["rendimentos_locais"] if r["ano"] == 2027]
    assert len(locais_2027) == 2

    lancs_2027 = [r for r in tabelas["rendimentos_lancamentos"] if r["ano"] == 2027]
    assert len(lancs_2027) == 1  # local "Zerado" não gera lançamento

    esperado = calcular_saldo_dezembro(
        [r for r in tabelas["rendimentos_lancamentos"] if r["ano"] == 2026 and r["local_id"] == 10],
        1.0,
    )
    assert lancs_2027[0]["mes"] == 1
    assert lancs_2027[0]["tipo"] == "aporte"
    assert lancs_2027[0]["valor"] == esperado
    assert lancs_2027[0]["nota"] == nota_saldo_anterior(2026)
    assert lancs_2027[0]["ignorar_reflexo"] is True
