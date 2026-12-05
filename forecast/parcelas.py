from __future__ import annotations
import re
from datetime import date
from .modelos import Transacao, Compromisso
from .normalizacao import chave_descricao

_PARCELA = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})")


def parcelas_restantes(historico: list[Transacao], hoje: date) -> list[Compromisso]:
    """Lê 'n/m' da descrição (hipótese: é parcela) e projeta as que faltam, uma por mês."""
    ultima = {}
    for t in historico:
        m = _PARCELA.search(t.descricao)
        if not m or t.valor >= 0:
            continue
        n, total = int(m.group(1)), int(m.group(2))
        if not (1 <= n <= total <= 60):
            continue
        k = chave_descricao(t.descricao)
        if k not in ultima or t.data > ultima[k][0].data:
            ultima[k] = (t, n, total)
    saida = []
    for t, n, total in ultima.values():
        for i in range(1, total - n + 1):
            mes = t.data.month - 1 + i
            d = date(t.data.year + mes // 12, mes % 12 + 1, min(t.data.day, 28))
            if d > hoje:
                saida.append(Compromisso(d, chave_descricao(t.descricao), t.valor, "parcela"))
    return sorted(saida, key=lambda c: c.data)
