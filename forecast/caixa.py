"""Fase 1: saldo de caixa projetado até o fim do mês, só com o que é comprometido ou recorrente.

Visão de caixa (sugestão, a confirmar): caixa = contas correntes; cartão entra como fatura
no dia do pagamento. Assim a compra no cartão e o pagamento da fatura não contam duas vezes,
e transferências entre contas próprias se anulam ao somar as contas.
"""
from __future__ import annotations
from calendar import monthrange
from dataclasses import dataclass, asdict, field
from datetime import date
from .modelos import Transacao
from .recorrentes import detectar_recorrentes, proximas_ocorrencias
from .cartao import fatura_aberta
from .projecao import projetar_saldo


@dataclass
class Premissas:
    dia_fechamento_cartao: int = 14   # inferido das faturas (sugestão)
    dia_pagamento_cartao: int = 16    # dia em que ele costuma pagar (inferido; vencimento é 23)
    meses_para_recorrentes: int = 6   # janela de histórico para detectar recorrentes
    fim: date | None = None           # padrão: último dia do mês calendário


@dataclass
class Resultado:
    hoje: date
    fim: date
    saldo_hoje: float
    entradas_esperadas: list = field(default_factory=list)
    saidas_comprometidas: list = field(default_factory=list)
    saldo_fim: float = 0.0
    menor_saldo: float = 0.0
    dia_menor_saldo: date | None = None
    premissas: dict = field(default_factory=dict)


def projetar_mes(saldo_caixa: float, conta_corrente: list[Transacao], cartao: list[Transacao],
                 hoje: date, p: Premissas = Premissas()) -> Resultado:
    fim = p.fim or date(hoje.year, hoje.month, monthrange(hoje.year, hoje.month)[1])
    passado = [t for t in conta_corrente if t.data <= hoje]
    ent = proximas_ocorrencias(detectar_recorrentes(passado, sinal=+1, ultimos_meses=p.meses_para_recorrentes),
                               passado, hoje, fim)
    sai = proximas_ocorrencias(detectar_recorrentes(passado, sinal=-1, ultimos_meses=p.meses_para_recorrentes),
                               passado, hoje, fim)
    fat = fatura_aberta(cartao, hoje, p.dia_fechamento_cartao, p.dia_pagamento_cartao)
    if fat and hoje < fat.data <= fim:
        sai.append(fat)
    proj = projetar_saldo(saldo_caixa, hoje, fim, sai, ent)
    return Resultado(hoje, fim, round(saldo_caixa, 2), [asdict(e) for e in ent], [asdict(s) for s in sai],
                     proj.saldo_por_dia[fim], proj.menor_saldo, proj.dia_menor_saldo, asdict(p))
