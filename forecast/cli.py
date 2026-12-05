"""Roda a fase 1 com dados do AUVP: python3 -m forecast.cli [AAAA-MM-DD] [--snapshot caminho.json]

O snapshot tem dados reais: salve fora de qualquer repositório ou pasta pública.
"""
from __future__ import annotations
import json, sys
from datetime import date
from .auvp import ClienteAUVP, para_transacao
from .caixa import projetar_mes


def main(argv: list[str]) -> None:
    hoje = date.fromisoformat(argv[0]) if argv and not argv[0].startswith("--") else date.today()
    snap = argv[argv.index("--snapshot") + 1] if "--snapshot" in argv else None
    c = ClienteAUVP()
    saude = c.ler("saude_das_conexoes")
    contas = c.ler("listar_contas")["contas"]
    brutas = c.transacoes(date(hoje.year - 2, 1, 1), date(hoje.year + 1, 12, 31))
    if snap:
        json.dump({"contas": contas, "transacoes": brutas, "saude": saude}, open(snap, "w"), ensure_ascii=False)
    correntes = {k["nome"] for k in contas if k["tipo"] == "BANK"}
    cartoes = {k["nome"] for k in contas if k["tipo"] == "CREDIT"}
    # visão de caixa: todas as transações das contas correntes (inclusive as marcadas como ignoradas,
    # porque pagamento de fatura e transferência entre contas são movimento real de caixa)
    cc = [para_transacao({**t, "transferenciaInterna": False}) for t in brutas if t["conta"] in correntes]
    cartao = [para_transacao(t) for t in brutas if t["conta"] in cartoes and not t["ignorada"]]
    saldo = sum(k["saldo"] for k in contas if k["tipo"] == "BANK")
    r = projetar_mes(saldo, cc, cartao, hoje)
    saida = {"sincronizado_em": [x["lastUpdatedAt"] for x in saude["conexoes"]],
             "reconectar": any(x["needsReconnect"] for x in saude["conexoes"]), **r.__dict__}
    print(json.dumps(saida, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
