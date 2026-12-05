"""Dados 100% fictícios para testes e demonstrações. Nunca use dados reais no repositório."""
from datetime import date
from .modelos import Transacao


def historico_ficticio() -> list[Transacao]:
    t = []
    for mes in range(6, 12):  # jun..nov de 2026
        t.append(Transacao(date(2026, mes, 5), "SALARIO EMPRESA X", 5000.0))
        t.append(Transacao(date(2026, mes, 10), "ASSINATURA STREAMING", -39.9))
        t.append(Transacao(date(2026, mes, 12), "ACADEMIA", -120.0))
        t.append(Transacao(date(2026, mes, 20), "MERCADO", -300.0 - 20 * (mes % 3)))
    t.append(Transacao(date(2026, 11, 15), "CURSO ONLINE 6/7", -250.0))
    t.append(Transacao(date(2026, 10, 15), "CURSO ONLINE 5/7", -250.0))
    t.append(Transacao(date(2026, 11, 18), "TRANSFERENCIA POUPANCA", -500.0, interna=True))
    return t
