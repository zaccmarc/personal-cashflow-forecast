from __future__ import annotations
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
from .modelos import Transacao, Recorrente, Compromisso
from .normalizacao import chave_descricao


def _por_dia_do_mes(itens: list[Transacao], folga: int = 5) -> list[list[Transacao]]:
    """Separa lançamentos de mesma descrição que caem em épocas diferentes do mês (ex.: dia 15 e dia 30)."""
    itens = sorted(itens, key=lambda t: t.data.day)
    grupos, atual = [], [itens[0]]
    for a, b in zip(itens, itens[1:]):
        if b.data.day - a.data.day > folga:
            grupos.append(atual)
            atual = []
        atual.append(b)
    grupos.append(atual)
    if len(grupos) > 1 and grupos[0][0].data.day + 31 - grupos[-1][-1].data.day <= folga:
        grupos[0] = grupos.pop() + grupos[0]   # dia 30 e dia 1 são a mesma época
    return grupos


def _por_valor(itens: list[Transacao], minimo: int, folga: int, tolerancia: float = 0.01) -> list[list[Transacao]]:
    """Separa entradas de mesma descrição por valor quase igual (ex.: salário em duas parcelas e 13º, todos
    "Transferência Recebida"). Entradas avulsas entre as duas épocas emendam os dias em um grupo só; o valor
    fixo de cada parcela desfaz isso. Só separa valores vistos em `minimo` meses, um por mês e na mesma época;
    o resto volta junto."""
    grupos, resto = [], []
    itens = sorted(itens, key=lambda t: t.valor)
    while itens:
        g = [t for t in itens if t.valor - itens[0].valor <= abs(itens[0].valor) * tolerancia]
        itens = itens[len(g):]
        dia = median(t.data.day for t in g)
        na_epoca = sum(min(abs(t.data.day - dia), 31 - abs(t.data.day - dia)) <= folga for t in g)
        meses = {(t.data.year, t.data.month) for t in g}
        if len(meses) >= minimo and len(g) == len(meses) and na_epoca >= max(minimo, 0.75 * len(g)):
            grupos.append(g)
        else:
            resto += g
    return grupos + ([resto] if resto else [])


def detectar_recorrentes(transacoes: list[Transacao], minimo: int = 3, tolerancia_valor: float = 0.15,
                         tolerancia_dias: int = 5, sinal: int = -1, ultimos_meses: int | None = None) -> list[Recorrente]:
    """Grupo = mesma descrição normalizada e mesma época do mês, ~1 por mês, valor estável.
    sinal=-1 busca saídas, sinal=+1 entradas. Sugestão: o usuário aprova."""
    if ultimos_meses and transacoes:
        ref = max(t.data for t in transacoes)
        limite = date(ref.year - (ref.month <= ultimos_meses), (ref.month - ultimos_meses - 1) % 12 + 1, 1)
        transacoes = [t for t in transacoes if t.data >= limite]
    brutos = defaultdict(list)
    for t in transacoes:
        if not t.interna and t.valor * sinal > 0:
            brutos[chave_descricao(t.descricao)].append(t)
    grupos = [(c, g) for c, itens in brutos.items() for g in _por_dia_do_mes(itens)]
    if sinal > 0:   # só entradas: em gasto variável, valores repetidos por acaso virariam recorrentes
        grupos = [(c, s) for c, g in grupos
                  for s in (_por_valor(g, minimo, tolerancia_dias)
                            if g and max(t.data.day for t in g) - min(t.data.day for t in g) > 2 * tolerancia_dias else [g])]
    ref = max((t.data for t in transacoes), default=None)
    achados = []
    for chave, itens in grupos:
        tipico = median(t.valor for t in itens)
        perto = [t for t in itens if abs(t.valor - tipico) <= abs(tipico) * tolerancia_valor]
        por_mes = {}
        for t in perto:  # no máximo um por mês: o mais próximo do valor típico
            k = (t.data.year, t.data.month)
            if k not in por_mes or abs(t.valor - tipico) < abs(por_mes[k].valor - tipico):
                por_mes[k] = t
        meses = {(t.data.year, t.data.month) for t in itens}
        if len(itens) > 1.5 * len(meses):   # vários por mês = gasto variável, não recorrente
            continue
        if len(por_mes) < minimo or (ref - max(t.data for t in por_mes.values())).days > 31 + tolerancia_dias:
            continue
        valores = list(por_mes.values())
        achados.append(Recorrente(chave, round(median(t.valor for t in valores), 2),
                                  int(median(t.data.day for t in valores)), len(valores)))
    # o banco às vezes corta o nome ("streaming tv" e "streaming t"): mesma cobrança, fica só a de nome completo
    corta = lambda a, b: a is not b and len(a.descricao) >= 8 and b.descricao.startswith(a.descricao) and a.descricao != b.descricao \
        and abs(a.valor_tipico - b.valor_tipico) <= 0.01 * abs(b.valor_tipico) and abs(a.dia_tipico - b.dia_tipico) <= 3
    return [a for a in achados if not any(corta(a, b) for b in achados)]


def _meses(de: date, ate: date) -> list[tuple[int, int]]:
    out, a, m = [], de.year, de.month
    while (a, m) <= (ate.year, ate.month):
        out.append((a, m))
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def proximas_ocorrencias(rec: list[Recorrente], historico: list[Transacao], hoje: date, fim: date,
                         folga: int = 7) -> list[Compromisso]:
    """Recorrentes entre hoje e fim que ainda não foram lançados (mesma descrição e época do mês)."""
    saida = []
    for r in rec:
        for ano, mes in _meses(hoje, fim):
            d = date(ano, mes, min(r.dia_tipico, 28))
            ja = any(chave_descricao(t.descricao) == r.descricao and (t.data.year, t.data.month) == (ano, mes)
                     and abs(t.data.day - r.dia_tipico) <= folga and t.valor * r.valor_tipico > 0 for t in historico)
            if not ja and hoje < d <= fim:
                saida.append(Compromisso(d, r.descricao, r.valor_tipico, "recorrente"))
    return sorted(saida, key=lambda c: c.data)
