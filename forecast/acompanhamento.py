"""Quanto do mês já foi para "outras coisas": o gasto que não é conta, parcela, compra da lista, meta nem gasto planejado.

Conta pela data do gasto, na conta e no cartão. O que o plano esperava até hoje e não foi reconhecido pelo nome no extrato é abatido
pelo valor previsto, porque o banco costuma esconder o nome (a feira vira "Pix para CPF"). Nada aqui grava.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import date, timedelta
from .compras import _N_DE_M, _conta_no_orcamento, _palavras, baixas, compras_a_sair, ler_compras
from .decisoes import eventos_decididos, ids_ignorados, naturezas, recorrentes_manuais
from .normalizacao import chave_descricao

ORDEM = {"conta": 0, "evento": 1, "compra": 2, "plano": 3}


def _esperados(dados: dict, dec: list[dict], detectados: list[dict], ini: date, ult: date, ocorrencias, no_caminho: set) -> list[dict]:
    """O que o plano espera no mês inteiro: contas, eventos, compras já feitas e `plano_gasto`."""
    out, k = [], ini.isoformat()[:7]
    por = lambda tipo, nome, texto, valor, dia, folga=7, **x: out.append(
        {"tipo": tipo, "nome": nome, "texto": texto, "valor": abs(float(valor)), "data": dia, "folga": folga, "abate": True, **x})
    for r in detectados:
        por("conta", r["descricao"], r["descricao"], r["valor"], date(ini.year, ini.month, min(r["dia"], 28)), abate=False)   # atrasada: o motor já a tirou do plano
    for r in recorrentes_manuais(dec):
        if r["valor"] < 0:
            por("conta", r["descricao"], r["texto"], r["valor"], date(ini.year, ini.month, min(r["dia"], 28)))
    metas = {str(d["valor"].get("descricao", d["alvo"])) for d in dec if d.get("tipo") == "evento_futuro" and d["valor"].get("meta")}
    for e in eventos_decididos(dec)[0]:
        if e.valor < 0 and ini <= e.data <= ult:
            por("evento", e.descricao, chave_descricao(e.descricao), e.valor, e.data, abate=e.descricao not in metas and not e.descricao.startswith("quitação "))
    for c in ler_compras(dados.get("compra", [])):
        if c["status"] == "comprada" and not c["transacao_id"] and c["id"] not in no_caminho and c["comprada_em"][:7] == k and c["valor"]:
            por("compra", c["nome"], chave_descricao(c["nome"]), c["valor"] / c["parcelas"], date.fromisoformat(c["comprada_em"]))
    for d in dec:
        v = d["valor"]
        if d.get("tipo") != "plano_gasto" or v.get("teto"):
            continue
        try:
            for dia in ocorrencias(v, ini, ult):
                por("plano", str(d["alvo"]), chave_descricao(str(v.get("texto") or d["alvo"])), v["valor"], dia, 3 if v.get("dia_semana") else 7, mensal=not v.get("dia_semana"))
        except (KeyError, ValueError):
            continue   # a visão mensal já avisa
    return sorted(out, key=lambda e: (ORDEM[e["tipo"]], e["data"]))


def _reconhece(e: dict, t: dict) -> bool:
    if abs((t["dia"] - e["data"]).days) > e["folga"]:
        return False
    nome = bool(e["texto"]) and e["texto"] in t["chave"] or bool(_palavras(e["texto"]) & _palavras(t["chave"]))
    return nome and 0.5 * e["valor"] <= t["v"] <= 1.5 * e["valor"] or e["tipo"] != "plano" and abs(t["v"] - e["valor"]) <= 0.03 * e["valor"] \
        and abs((t["dia"] - e["data"]).days) <= 3


def outras_coisas(dados: dict, dec: list[dict], detectados: list[dict], ini: date, ult: date, hoje: date, ocorrencias, nome) -> dict:
    """{usado, itens, nao_reconhecidos, feitos, a_sair}. `feitos` = (nome, data) dos `plano_gasto` do mês que o extrato já trouxe;
    `a_sair` = os de uma vez por mês que venceram há até 3 dias sem nenhum gasto parecido no extrato: ainda vão sair."""
    nat, _ = naturezas(dados["caixinha"], dec)
    fora = ids_ignorados(dec) | {c["transacao_id"] for c in ler_compras(dados.get("compra", [])) if c["transacao_id"]}
    fora |= {b["transacao"]["transacao_id"] for b in baixas(dados, hoje)["baixas"]}
    reembolso = {str(d["alvo"]) for d in dec if d.get("tipo") == "entrada_extra" and d["valor"].get("reembolso")}
    gastos, volta = [], 0.0
    for t in dados["transacao"]:
        dia, v, desc, i = date.fromisoformat(str(t["data"])[:10]), float(t["valor"]), str(t["descricao"]), str(t["id_externo"])
        if not ini <= dia <= min(ult, hoje) or i in fora or not _conta_no_orcamento(t):
            continue
        p = _N_DE_M.search(desc)
        if v > 0:
            volta += v if i in reembolso or "estorno" in desc.lower() else 0
        elif nat.get(str(t.get("caixinha_id") or "")) not in ("quitacao", "poupanca") and not (p and int(p[1]) > 1):
            gastos.append({"dia": dia, "v": -v, "desc": desc, "chave": chave_descricao(desc)})
    abate, passou, feitos, falta, a_sair = 0.0, 0.0, set(), [], set()
    for e in _esperados(dados, dec, detectados, ini, ult, ocorrencias, compras_a_sair(dados, hoje)):
        t = min((t for t in gastos if _reconhece(e, t)), key=lambda t: (abs((t["dia"] - e["data"]).days), abs(t["v"] - e["valor"])), default=None)
        if t:
            gastos.remove(t)
            if e["tipo"] == "plano":
                feitos.add((e["nome"], e["data"].isoformat()))
                passou += max(0.0, t["v"] - e["valor"])   # o que passou do planejado também é "outras coisas"
        elif e.get("mensal") and hoje <= ult and timedelta(0) <= hoje - e["data"] <= timedelta(days=3) and not any(
                0.5 * e["valor"] <= t["v"] <= 1.5 * e["valor"] and t["dia"] >= e["data"] for t in gastos):
            a_sair.add((e["nome"], e["data"].isoformat()))
        elif e["abate"] and e["data"] <= hoje:
            abate += e["valor"]
            falta.append({"nome": e["nome"], "data": e["data"].isoformat(), "valor": round(e["valor"], 2)})
    por = defaultdict(float)
    for t in gastos:
        por[nome(t["desc"])] += t["v"]
    return {"usado": round(max(0.0, sum(por.values()) + passou - volta - abate), 2),
            "itens": [[n, round(v, 2)] for n, v in sorted(por.items(), key=lambda x: -x[1])],
            "acima_do_planejado": round(passou, 2), "estornos": round(volta, 2), "nao_reconhecidos": falta, "feitos": feitos, "a_sair": a_sair}
