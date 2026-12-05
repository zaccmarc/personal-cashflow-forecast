from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
from .modelos import Compromisso


@dataclass(frozen=True)
class Projecao:
    saldo_por_dia: dict[date, float]
    menor_saldo: float
    dia_menor_saldo: date
    comprometido_total: float


def projetar_saldo(saldo_hoje: float, hoje: date, fim: date, compromissos: list[Compromisso],
                   entradas: list[Compromisso] | None = None) -> Projecao:
    """Saldo dia a dia só com o que é comprometido/esperado (sem gasto variável)."""
    eventos = [c for c in compromissos + (entradas or []) if hoje < c.data <= fim]
    saldo, dia, serie = saldo_hoje, hoje, {}
    while dia < fim:
        dia += timedelta(days=1)
        saldo += sum(e.valor for e in eventos if e.data == dia)
        serie[dia] = round(saldo, 2)
    dia_min = min(serie, key=serie.get)
    return Projecao(serie, serie[dia_min], dia_min, round(sum(c.valor for c in compromissos if hoje < c.data <= fim), 2))
