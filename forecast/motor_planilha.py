"""Motor lendo SÓ do que veio da planilha (matrizes das abas), nunca direto do AUVP."""
from __future__ import annotations
from datetime import date, timedelta
from .caixa import projetar_mes, Premissas
from .modelos import Transacao
from .pipeline import de_matriz
from .pode_gastar import posso_gastar
from .projecao import projetar_saldo


def _t(l: dict) -> Transacao:
    return Transacao(date.fromisoformat(str(l["data"])[:10]), l["descricao"], float(l["valor"]), bool(int(l["interna"])))


def rodar(m_transacao, m_conta, m_saldo, hoje: date, dias: int = 60, p: Premissas | None = None, filtro=None):
    tr, contas, saldos = de_matriz("transacao", m_transacao), de_matriz("conta", m_conta), de_matriz("saldo_snapshot", m_saldo)
    if filtro:
        tr = filtro.aplicar(tr)
    tipo = {c["id_externo"]: c["tipo"] for c in contas}
    cc = [_t({**l, "interna": 0}) for l in tr if tipo.get(l["conta_id_externo"]) == "BANK"]
    cartao = [_t(l) for l in tr if tipo.get(l["conta_id_externo"]) == "CREDIT" and not int(l["ignorada"])]
    saldo = sum(float(s["saldo"]) for s in saldos if tipo.get(s["conta_id_externo"]) == "BANK")
    p = p or Premissas(meses_para_recorrentes=3)
    p.fim = hoje + timedelta(days=dias)
    r = projetar_mes(saldo, cc, cartao, hoje, p)
    passado = [t for t in cc if t.data <= hoje]
    from .recorrentes import detectar_recorrentes, proximas_ocorrencias
    ent = proximas_ocorrencias(detectar_recorrentes(passado, sinal=+1, ultimos_meses=3), passado, hoje, p.fim)
    sai = proximas_ocorrencias(detectar_recorrentes(passado, sinal=-1, ultimos_meses=3), passado, hoje, p.fim)
    # faturas dos ciclos seguintes dentro da janela: só o que o banco já lançou
    d = hoje
    ciclos = []
    while d < p.fim:
        f = None
        from .cartao import fatura_aberta
        f = fatura_aberta(cartao, d, p.dia_fechamento_cartao, p.dia_pagamento_cartao)
        if f and hoje < f.data <= p.fim and all(f.data != x.data for x in ciclos):
            ciclos.append(f)
        d += timedelta(days=28)
    proj = projetar_saldo(saldo, hoje, p.fim, sai + ciclos, ent)
    return {"saldo_caixa": round(saldo, 2), "entradas": ent, "saidas_recorrentes": sai, "faturas": ciclos,
            "saldo_fim": proj.saldo_por_dia[p.fim], "menor_saldo": proj.menor_saldo,
            "dia_menor_saldo": proj.dia_menor_saldo, "posso_gastar": posso_gastar(proj.saldo_por_dia, hoje),
            "saldo_por_dia": proj.saldo_por_dia}
