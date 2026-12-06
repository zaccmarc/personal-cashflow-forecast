"""Gera o dashboard HTML (arquivo único) a partir da planilha: python3 -m forecast.dashboard --dados PASTA --saida arq.html"""
from __future__ import annotations
import argparse, json
from collections import defaultdict
from datetime import date
from pathlib import Path
from .decisoes import ler_premissas, ler_decisoes, ids_ignorados
from .normalizacao import chave_descricao
from .recorrentes import detectar_recorrentes
from .servico import carregar_dir, calcular, montar_filtro, _tx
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
    """Saídas reais por mês em 3 tipos: recorrentes, parcelas e variável (todo o resto).
    Sem transferência interna nem pagamento de fatura; compra no cartão conta no dia da compra."""
    prem = ler_premissas(dados["premissa"])
    ign = ids_ignorados(ler_decisoes(dados["decisao"]))
    tipo = {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    todas = [t for t in dados["transacao"] if str(t["id_externo"]) not in ign]
    cc = [_tx(l, False) for l in todas if tipo.get(l["conta_id_externo"]) == "BANK"]
    cart = [_tx(l) for l in todas if tipo.get(l["conta_id_externo"]) == "CREDIT" and not int(l.get("ignorada") or 0)]
    lanc = [t for t in cc + cart if t.descricao.strip().lower() not in PAGAMENTOS]
    passado = [t for t in lanc if t.data <= hoje and not e_parcela(t.descricao)]
    chaves_rec = {r.descricao for r in detectar_recorrentes(passado, sinal=-1, ultimos_meses=int(prem["recorrentes_meses"]))}
    ms, a, m = [], hoje.year, hoje.month
    for _ in range(meses):
        ms.append(f"{a}-{m:02d}")
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    ms = sorted(ms)
    tot = {k: {"Recorrentes": 0.0, "Parcelas": 0.0, "Variável": 0.0} for k in ms}
    itens = {"Recorrentes": defaultdict(lambda: defaultdict(float)), "Parcelas": defaultdict(lambda: defaultdict(float))}
    for t in lanc:
        k = f"{t.data.year}-{t.data.month:02d}"
        if t.valor >= 0 or k not in tot or t.data > hoje or t.interna:
            continue
        g = "Parcelas" if e_parcela(t.descricao) else "Recorrentes" if chave_descricao(t.descricao) in chaves_rec else "Variável"
        tot[k][g] += -t.valor
        if g in itens:
            itens[g][chave_descricao(t.descricao)][k] += -t.valor
    top = {g: sorted(({"item": i, "meses": {k: round(v.get(k, 0.0), 2) for k in ms}} for i, v in d.items()),
                     key=lambda x: -sum(x["meses"].values()))[:6] for g, d in itens.items()}
    return {"meses": ms, "totais": {k: {g: round(v, 2) for g, v in d.items()} for k, d in tot.items()}, "maiores": top,
            "mes_parcial": f"{hoje.year}-{hoje.month:02d}"}


def gerar(dados: dict, hoje: date, filtro=None) -> str:
    r = calcular(dados, hoje, filtro, serie=True)
    r["gasto_caixinhas"] = gasto_por_caixinha(dados, hoje)
    r["gasto_tipos"] = gasto_por_tipo(dados, hoje)
    return MODELO.read_text().replace("__DATA__", json.dumps(r, ensure_ascii=False, default=str))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dados", default=".")
    p.add_argument("--hoje")
    p.add_argument("--saida", required=True)
    a = p.parse_args()
    d = carregar_dir(a.dados)
    Path(a.saida).write_text(gerar(d, date.fromisoformat(a.hoje) if a.hoje else date.today()))
