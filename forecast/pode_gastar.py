"""'Posso gastar': maior gasto diário constante d que mantém o saldo >= reserva em todo dia da janela.

d = min_t (saldo_t - reserva) / t, com t = dias a partir de hoje. Semana = 7d, mês = 30d.
Esta versão usa só o que já é comprometido/recorrente; o gasto variável entra depois (médias de 90 e 180 dias).
"""
from __future__ import annotations
from datetime import date
from math import floor


def posso_gastar(saldo_por_dia: dict[date, float], hoje: date, reserva: float = 0.0) -> dict:
    melhor, dia_critico = None, None
    for dia, saldo in sorted(saldo_por_dia.items()):
        t = (dia - hoje).days
        if t <= 0:
            continue
        d = (saldo - reserva) / t
        if melhor is None or d < melhor:
            melhor, dia_critico = d, dia
    d = max(floor((melhor or 0) * 100) / 100, 0.0)   # para baixo: o teto mostrado nunca estoura a reserva
    return {"por_dia": d, "por_semana": round(7 * d, 2), "por_mes": round(30 * d, 2), "dia_critico": dia_critico}
