"""Dinheiro em centavos (ADR-005, RISK-FIN-R11).

Regra: dentro do sistema, valor é `int` em centavos. Reais só nas bordas:
- entrada (formulário, webhook do gateway): `to_cents`, uma vez, com arredondamento de meio para cima;
- saída (JSON do frontend, chamada ao gateway): `to_reais`.
Percentuais em basis points (15% = 1500), aplicados com `apply_bps`. Nada de float em conta de dinheiro.
"""

from decimal import ROUND_HALF_UP, Decimal

_CENT = Decimal("0.01")


def to_cents(reais) -> int | None:
    """Reais (Decimal, str, int ou float vindo de JSON) → centavos. None continua None.

    float passa por str: 0.1 + 0.2 vira "0.30000000000000004", que arredonda certo para 30 centavos."""
    if reais is None:
        return None
    if isinstance(reais, bool):
        raise TypeError("valor em reais não pode ser booleano")
    d = reais if isinstance(reais, Decimal) else Decimal(str(reais))
    return int(d.quantize(_CENT, rounding=ROUND_HALF_UP) * 100)


def to_reais(cents: int | None) -> float | None:
    """Centavos → reais para o JSON do frontend e para o gateway. O float sai exato com 2 casas (shortest repr)."""
    if cents is None:
        return None
    return float(Decimal(int(cents)) / 100)


def apply_bps(cents: int, bps: int) -> int:
    """Percentual em basis points sobre um valor em centavos, com arredondamento de meio para cima."""
    return int((Decimal(int(cents)) * int(bps) / 10000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def prorate(cents: int, part: int, whole: int) -> int:
    """Parte proporcional (part/whole) de um valor, com arredondamento de meio para cima. Ex.: dias restantes do mês."""
    if whole <= 0:
        raise ValueError("o total precisa ser positivo")
    part = max(0, min(part, whole))
    return int((Decimal(int(cents)) * part / whole).quantize(Decimal(1), rounding=ROUND_HALF_UP))
