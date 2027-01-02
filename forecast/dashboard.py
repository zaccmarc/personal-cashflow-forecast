"""Gera o dashboard HTML (arquivo único) a partir da planilha: python3 -m forecast.dashboard --dados PASTA --saida arq.html"""
from __future__ import annotations
import argparse, json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from .decisoes import ler_premissas, ler_decisoes, ids_ignorados
from .normalizacao import chave_descricao
from .compras import ler_compras
from .meses import visao_mensal
from .recorrentes import detectar_recorrentes
from .servico import carregar_dir, calcular, montar_filtro, _tx
from .vr import resumo as resumo_vr
from .variavel import PAGAMENTOS, e_parcela

MODELO = Path(__file__).resolve().parent.parent / "dashboard" / "template.html"


def gasto_por_caixinha(dados: dict, hoje: date, meses: int = 3) -> dict:
    nome = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    chaves = []
    a, m = hoje.year, hoje.month
    for _ in range(meses):
        chaves.append(f"{a}-{m:02d}")
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    out = {k: defaultdict(float) for k in sorted(chaves)}
    for t in dados["transacao"]:
        v, k = float(t["valor"]), str(t["data"])[:7]
        if v < 0 and k in out and not int(t.get("interna") or 0) and t["descricao"].strip().lower() not in PAGAMENTOS:
            out[k][nome.get(str(t.get("caixinha_id") or ""), "Sem caixinha")] += -v
    cols = [c["nome"] for c in dados["caixinha"]] + ["Sem caixinha"]
    return {k: {c: round(v.get(c, 0.0), 2) for c in cols} for k, v in out.items()}


def gasto_por_tipo(dados: dict, hoje: date, meses: int = 6) -> dict:
    """Saídas reais por mês em 3 tipos: recorrentes, parcelas e variável (todo o resto), e por caixinha dentro de cada um.
    Sem transferência interna nem pagamento de fatura; compra no cartão conta no dia da compra."""
    prem = ler_premissas(dados["premissa"])
    ign = ids_ignorados(ler_decisoes(dados["decisao"]))
    tipo = {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    nome_cx = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    todas = [t for t in dados["transacao"] if str(t["id_externo"]) not in ign]
    pares = [(l, _tx(l, False)) for l in todas if tipo.get(l["conta_id_externo"]) == "BANK"]
    pares += [(l, _tx(l)) for l in todas if tipo.get(l["conta_id_externo"]) == "CREDIT" and not int(l.get("ignorada") or 0)]
    # transferência entre contas próprias não é gasto (o motor de caixa as soma e elas se anulam; aqui contaria em dobro)
    pares = [(l, t) for l, t in pares if t.descricao.strip().lower() not in PAGAMENTOS and not int(l.get("interna") or 0)
             and not t.descricao.strip().lower().startswith("transferência entre contas próprias")]
    passado = [t for _, t in pares if t.data <= hoje and not e_parcela(t.descricao)]
    chaves_rec = {r.descricao for r in detectar_recorrentes(passado, sinal=-1, ultimos_meses=int(prem["recorrentes_meses"]))}
    ms, a, m = [], hoje.year, hoje.month
    for _ in range(meses):
        ms.append(f"{a}-{m:02d}")
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    ms = sorted(ms)
    tipos = ("Recorrentes", "Parcelas", "Variável")
    tot = {k: {g: 0.0 for g in tipos} for k in ms}
    cx = {g: {k: defaultdict(lambda: {"total": 0.0, "itens": defaultdict(float)}) for k in ms} for g in (*tipos, "Todos")}
    for l, t in pares:
        k = f"{t.data.year}-{t.data.month:02d}"
        if t.valor >= 0 or k not in tot or t.data > hoje or t.interna:
            continue
        g = "Parcelas" if e_parcela(t.descricao) else "Recorrentes" if chave_descricao(t.descricao) in chaves_rec else "Variável"
        tot[k][g] += -t.valor
        c = nome_cx.get(str(l.get("caixinha_id") or ""), "Sem caixinha")
        for gg in (g, "Todos"):
            e = cx[gg][k][c]
            e["total"] += -t.valor
            e["itens"][t.descricao] += -t.valor
    caixinhas = {g: {k: {c: {"total": round(e["total"], 2),
                             "itens": [{"descricao": d, "valor": round(v, 2)} for d, v in
                                       sorted(e["itens"].items(), key=lambda x: -x[1])[:6]],
                             "n_itens": len(e["itens"])} for c, e in sorted(por.items(), key=lambda x: -x[1]["total"])}
                     for k, por in meses_.items()} for g, meses_ in cx.items()}
    return {"meses": ms, "totais": {k: {g: round(v, 2) for g, v in d.items()} for k, d in tot.items()},
            "caixinhas": caixinhas, "mes_parcial": f"{hoje.year}-{hoje.month:02d}"}


def lista_transacoes(dados: dict, hoje: date, dias: int = 185, a_frente: int = 90, limite: int = 1500) -> dict:
    """Para a aba Transações: o que o usuário pode ver e classificar (id, data, valor, categoria, conta e a caixinha de hoje),
    dos últimos `dias` até `a_frente` dias à frente (parcelas já lançadas no cartão). Sem transferência entre contas próprias."""
    cx = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    cat = {str(c["id_externo"]): c["nome"] for c in dados["categoria"]}
    conta = {str(c["id_externo"]): c for c in dados["conta"]}
    de, ate = (hoje - timedelta(days=dias)).isoformat(), (hoje + timedelta(days=a_frente)).isoformat()
    itens = [{"id": str(t["id_externo"]), "data": str(t["data"])[:10], "descricao": t["descricao"], "valor": round(float(t["valor"]), 2),
              "categoria": cat.get(str(t.get("categoria_id")), ""), "caixinha": cx.get(str(t.get("caixinha_id") or ""), ""),
              "conta": conta.get(str(t.get("conta_id_externo")), {}).get("tipo", ""),
              "conta_nome": conta.get(str(t.get("conta_id_externo")), {}).get("nome", "")}
             for t in dados["transacao"] if de <= str(t["data"])[:10] <= ate and not int(t.get("interna") or 0)]
    itens.sort(key=lambda x: (x["data"], x["id"]), reverse=True)
    metas = {c["nome"]: float(c.get("meta_pct") or 0) for c in dados["caixinha"]}
    return {"itens": itens[:limite], "total": len(itens), "caixinhas": [c["nome"] for c in dados["caixinha"]], "metas": metas}


def ligar_plano(r: dict) -> None:
    """Leva o plano da aba Compras (lista, gastos planejados, limite de outras coisas e meta) para a aba Forecasting, para as duas mostrarem o
    mesmo saldo. Com plano, o "teto recomendado" sai da página: ele não conhece a lista de compras e diria outro limite."""
    p = r["meses"].pop("dia_a_dia")
    if "serie" not in r or not (r["meses"]["tem_regras"] or any(c["status"] == "planejada" for c in r["compras"])):
        return
    dias = sorted(r["serie"]["sem_variavel"])
    s = {d: p["saldo"][d] for d in dias}
    itens = [i for i in p["itens"] if dias[0] <= i["data"] <= dias[-1]]
    r["serie"] = {"plano": s, **{k: v for k, v in r["serie"].items() if k != "teto"}}
    for d in dias:
        c = r["calendario"][d]
        c["saldo"] = {"plano": s[d], **{k: v for k, v in c["saldo"].items() if k != "teto"}}
        c["variavel"].pop("teto", None)
        c["plano"] = [i for i in itens if i["data"] == d]
    pior, res = min(s, key=s.get), r["definicoes_usadas"]["reserva_minima"]
    neg = [d for d in dias if s[d] < float(res) - 0.005]
    r["comportamento"] = [{"cenario": "plano", "por_dia": None,   # o gasto do plano tem data e limite, não é um valor por dia
                           "saldo_final": s[dias[-1]], "menor_saldo": s[pior], "dia_menor_saldo": pior,
                           "primeiro_dia_abaixo_da_reserva": neg[0] if neg else None, "ultimo_dia_abaixo_da_reserva": neg[-1] if neg else None},
                          *(c for c in r["comportamento"] if c["cenario"] != "teto")]
    r["plano"] = {"eventos": itens}


def _resultado(dados: dict, hoje: date, filtro=None) -> dict:
    r = calcular(dados, hoje, filtro, serie=True)
    r["transacoes"] = lista_transacoes(dados, hoje)
    r["gasto_caixinhas"] = gasto_por_caixinha(dados, hoje)
    r["gasto_tipos"] = gasto_por_tipo(dados, hoje)
    r["meses"] = visao_mensal(dados, hoje)
    r["compras"] = [{k: v for k, v in c.items() if k not in ("descartadas", "linha")} for c in ler_compras(dados.get("compra", []))]
    ligar_plano(r)
    r["vr"] = resumo_vr(dados, hoje)   # só para a aba VR; não entra em nenhuma conta do caixa
    return r


def gerar(dados: dict, hoje: date, filtro=None, dados_pluggy: dict | None = None) -> str:
    """Com `dados_pluggy`, embute as duas fontes e o botão AUVP/Pluggy; sem ele, o dashboard é o de sempre."""
    r = _resultado(dados, hoje, filtro)
    if dados_pluggy is not None:
        r = {"fontes": {"auvp": r, "pluggy": _resultado(dados_pluggy, hoje, filtro)}}
    return MODELO.read_text().replace("__DATA__", json.dumps(r, ensure_ascii=False, default=str))


CALCULADORA = Path(__file__).resolve().parent.parent / "dashboard" / "calculadora.html"


def _mini(dados: dict, hoje: date, filtro=None) -> dict:
    r = calcular(dados, hoje, filtro, serie=True)
    df = r["definicoes_usadas"]
    return {"hoje": r["hoje"], "reserva": df["reserva_minima"], "cartao": df["cartao"],
            "serie": {k: v for k, v in r["serie"].items() if k in ("sem_variavel", "regra_de_tres", "media_longa")}}


def gerar_calculadora(dados: dict, hoje: date, filtro=None, dados_pluggy: dict | None = None) -> str:
    """Versão enxuta para celular: só o necessário para simular uma compra. Com `dados_pluggy`, traz o botão AUVP | Pluggy."""
    mini = _mini(dados, hoje, filtro)
    if dados_pluggy is not None:
        mini = {"fontes": {"auvp": mini, "pluggy": _mini(dados_pluggy, hoje, filtro)}}
    return CALCULADORA.read_text().replace("__DATA__", json.dumps(mini, ensure_ascii=False, default=str))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dados", default=".")
    p.add_argument("--hoje")
    p.add_argument("--saida", required=True)
    p.add_argument("--pluggy-item", action="append", default=[], help="itemId do Meu Pluggy: embute a 2ª fonte e o botão")
    p.add_argument("--parear-auvp", action="store_true", help="no modo Pluggy, herda caixinha e ignorados do AUVP (só para comparar)")
    p.add_argument("--calculadora", action="store_true", help="gera a calculadora de compra para celular")
    a = p.parse_args()
    d = carregar_dir(a.dados)
    h = date.fromisoformat(a.hoje) if a.hoje else date.today()
    dp = None
    if a.pluggy_item:
        from datetime import datetime, timedelta, timezone
        from .fontes.pluggy import ClientePluggy, ler_pluggy, dados_pluggy
        de = date(h.year - (h.month <= 6), (h.month - 7) % 12 + 1, 1)
        dp = dados_pluggy(d, ler_pluggy(ClientePluggy(), a.pluggy_item, de, h + timedelta(days=90)),
                          datetime.now(timezone.utc).isoformat(timespec="seconds"), a.parear_auvp)
    Path(a.saida).write_text(gerar_calculadora(d, h, dados_pluggy=dp) if a.calculadora else gerar(d, h, dados_pluggy=dp))
