"""Cartão de crédito na visão de caixa: a compra só sai do caixa quando a fatura é paga."""
from __future__ import annotations
from datetime import date
from .modelos import Transacao, Compromisso


def _dia(ano: int, mes: int, dia: int) -> date:
    return date(ano + (mes - 1) // 12, (mes - 1) % 12 + 1, min(dia, 28))


def fatura_aberta(compras: list[Transacao], hoje: date, dia_fechamento: int, dia_pagamento: int,
                  nome: str = "fatura cartão") -> Compromisso | None:
    """Fatura do ciclo atual: compras (e parcelas já lançadas) desde o último fechamento até hoje.
    Só o que já foi lançado (comprometido); o gasto variável até o fechamento fica para a fase 2.
    Premissas (do usuário): dia de fechamento e dia em que ele paga a fatura."""
    fech = _dia(hoje.year, hoje.month, dia_fechamento)
    inicio = fech if hoje >= fech else _dia(hoje.year, hoje.month - 1, dia_fechamento)
    proximo_fech = _dia(inicio.year, inicio.month + 1, dia_fechamento)
    total = sum(t.valor for t in compras if inicio <= t.data < proximo_fech and t.data <= hoje and not t.interna)
    # parcelas futuras que o banco já lançou com data dentro do ciclo também entram
    total += sum(t.valor for t in compras if hoje < t.data < proximo_fech and not t.interna)
    pagamento = _dia(proximo_fech.year, proximo_fech.month, dia_pagamento)
    if pagamento < proximo_fech:
        pagamento = _dia(proximo_fech.year, proximo_fech.month + 1, dia_pagamento)
    return Compromisso(pagamento, nome, round(total, 2), "fatura") if total < 0 else None
