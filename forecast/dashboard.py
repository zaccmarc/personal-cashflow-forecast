"""Gera o dashboard HTML (arquivo único) a partir da planilha: python3 -m forecast.dashboard --dados PASTA --saida arq.html"""
from __future__ import annotations
import argparse, json
from collections import defaultdict
from datetime import date
from pathlib import Path
from .servico import carregar_dir, calcular, montar_filtro
from .variavel import PAGAMENTOS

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


def gerar(dados: dict, hoje: date, filtro=None) -> str:
    r = calcular(dados, hoje, filtro, serie=True)
    r["gasto_caixinhas"] = gasto_por_caixinha(dados, hoje)
    return MODELO.read_text().replace("__DATA__", json.dumps(r, ensure_ascii=False, default=str))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dados", default=".")
    p.add_argument("--hoje")
    p.add_argument("--saida", required=True)
    a = p.parse_args()
    d = carregar_dir(a.dados)
    Path(a.saida).write_text(gerar(d, date.fromisoformat(a.hoje) if a.hoje else date.today()))
