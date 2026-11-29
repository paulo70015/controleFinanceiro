from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class RendimentoLocal:
    ano: int
    nome: str
    conta_vinculada_id: Optional[int] = None


@dataclass(frozen=True)
class RendimentoLancamento:
    ano: int
    mes: int
    local_id: int
    tipo: str
    valor: float
    nota: str = ""
    ignorar_reflexo: bool = False


def nota_saldo_anterior(ano_origem: int) -> str:
    """Nota canônica usada no lançamento de transporte de Dezembro para Janeiro."""
    return f"Saldo de Dez/{int(ano_origem)}"


def _arred2(valor: float) -> float:
    res = round(float(valor or 0.0), 2)
    return 0.0 if res == 0 else res


def calcular_saldo_dezembro(
    lancamentos: Iterable[dict],
    projecao_taxa: Optional[float] = None,
) -> float:
    """Calcula o saldo acumulado final de Dezembro (mês 12) de um local.

    Segue a mesma regra da tabela de Rendimentos:
      - Para cada mês 1..12: saldo = saldo + aporte - saque + rendimento_do_mes
      - Quando não há rendimento real no mês (qtd_rendimentos == 0), a taxa de
        projeção > 0 e o saldo antes do rendimento > 0, aplica-se o rendimento
        projetado (saldo * projecao_taxa / 100).
      - Lançamentos legados com nota 'Projeção' são ignorados no rendimento real.
    """
    por_mes: dict[int, dict] = {}
    for row in lancamentos or []:
        mes = int(row["mes"])
        if not 1 <= mes <= 12:
            continue
        bucket = por_mes.setdefault(
            mes,
            {"aporte": 0.0, "saque": 0.0, "rendimento": 0.0, "qtd_rendimentos": 0},
        )
        tipo = (row.get("tipo") or "").strip().lower()
        valor = float(row.get("valor") or 0.0)
        nota = (row.get("nota") or "").strip()

        if tipo == "aporte":
            bucket["aporte"] += valor
        elif tipo == "saque":
            bucket["saque"] += valor
        elif tipo == "rendimento" and nota != "Projeção":
            bucket["rendimento"] += valor
            bucket["qtd_rendimentos"] += 1

    taxa_val = float(projecao_taxa) if projecao_taxa is not None else 0.0
    taxa = taxa_val / 100.0 if taxa_val > 0 else 0.0

    saldo = 0.0
    for mes in range(1, 13):
        info = por_mes.get(mes)
        aporte = info["aporte"] if info else 0.0
        saque = info["saque"] if info else 0.0
        rendimento_real = info["rendimento"] if info else 0.0
        qtd_rend = info["qtd_rendimentos"] if info else 0

        saldo = _arred2(saldo + aporte - saque)
        if qtd_rend == 0 and taxa > 0 and saldo > 0:
            rendimento_mes = _arred2(saldo * taxa)
        else:
            rendimento_mes = _arred2(rendimento_real)
        saldo = _arred2(saldo + rendimento_mes)

    return saldo


def montar_lancamento_saldo_anterior(
    ano_origem: int,
    ano_destino: int,
    local_id_destino: int,
    saldo_dezembro: float,
) -> Optional[RendimentoLancamento]:
    """Monta o lançamento inicial de Janeiro a partir do saldo de Dezembro.

    Sempre marca `ignorar_reflexo=True` porque contas correntes já carregam o
    saldo acumulado dos anos anteriores.
    """
    saldo = _arred2(saldo_dezembro)
    if saldo == 0:
        return None
    tipo = "aporte" if saldo > 0 else "saque"
    return RendimentoLancamento(
        ano=int(ano_destino),
        mes=1,
        local_id=int(local_id_destino),
        tipo=tipo,
        valor=abs(saldo),
        nota=nota_saldo_anterior(ano_origem),
        ignorar_reflexo=True,
    )
