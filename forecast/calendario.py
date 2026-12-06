"""Visão de calendário: para cada dia do horizonte, o que entra, o que sai (fixos, parcelas, cartão, decisões),
o gasto variável estimado e o saldo projetado. Só organiza o que o motor já calculou; não decide nada."""
from __future__ import annotations
from datetime import date, timedelta
from .cartao import _dia
from .modelos import Compromisso, Transacao
from .variavel import e_parcela


def _ciclo(pagamento: date, fechamento: int) -> tuple[date, date]:
    """(início, fim exclusivo) das compras que caem na fatura paga em `pagamento`."""
    fim = _dia(pagamento.year, pagamento.month, fechamento)
    if fim > pagamento:
        fim = _dia(pagamento.year, pagamento.month - 1, fechamento)
    return _dia(fim.year, fim.month - 1, fechamento), fim


def _tipo(e: Compromisso) -> str:
    if e.valor > 0:
        return "entrada"
    return {"recorrente": "fixo", "fatura": "fatura", "parcela": "parcela"}.get(e.origem, "decisao")


def montar(hoje: date, fim: date, eventos: list[Compromisso], series: dict[str, dict[date, float]],
           variavel_dia: dict[str, dict[date, float]], cartao: list[Transacao], fechamento: int) -> dict:
    por_dia: dict[date, list[dict]] = {}
    for e in eventos:
        item = {"descricao": e.descricao, "valor": round(e.valor, 2), "tipo": _tipo(e)}
        if e.origem == "fatura":
            ini, f = _ciclo(e.data, fechamento)
            comp = [t for t in cartao if ini <= t.data < f and not t.interna and t.valor != 0]
            parc = sorted((t for t in comp if e_parcela(t.descricao)), key=lambda t: t.valor)
            outros = sorted((t for t in comp if not e_parcela(t.descricao)), key=lambda t: t.valor)
            item["parcelas"] = round(sum(t.valor for t in parc), 2)
            item["compras"] = round(sum(t.valor for t in outros), 2)
            item["detalhe"] = [{"descricao": t.descricao, "valor": round(t.valor, 2), "tipo": "parcela" if e_parcela(t.descricao) else "cartao"}
                               for t in parc + outros][:25]
        por_dia.setdefault(e.data, []).append(item)
    cal, d = {}, hoje
    while d < fim:
        d += timedelta(days=1)
        cal[d.isoformat()] = {
            "saldo": {k: s[d] for k, s in series.items()},
            "itens": sorted(por_dia.get(d, []), key=lambda i: i["valor"]),
            "variavel": {k: round(v.get(d, 0.0), 2) for k, v in variavel_dia.items()}}
    return cal
