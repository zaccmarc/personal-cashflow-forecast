"""Planilha 100% fictícia: uma conta corrente, um cartão, 2 caixinhas, 6 meses de histórico."""
import json
from datetime import date, timedelta
from pathlib import Path
from forecast.pipeline import ABAS, para_matriz

BANK, CARD = "b1", "c1"
HOJE = date(2026, 12, 5)


def dados_ficticios() -> dict:
    tr, n = [], 0

    def add(d, desc, v, conta=BANK, cx="", interna=0):
        nonlocal n
        n += 1
        tr.append({"fonte": "x", "id_externo": str(n), "conta_id_externo": conta, "data": d.isoformat(), "descricao": desc,
                   "valor": v, "tipo": "DEBIT" if v < 0 else "CREDIT", "interna": interna, "ignorada": 0,
                   "mes_referencia": "", "categoria_id": "9", "caixinha_id": cx, "tags": "", "visto_primeira_vez": "",
                   "visto_ultima_vez": ""})

    for m in range(6, 12):
        add(date(2026, m, 5), "SALARIO EMPRESA", 4000.0)
        add(date(2026, m, 10), "ALUGUEL", -1200.0, cx="1")
        add(date(2026, m, 20), "ASSINATURA STREAMING", -40.0, cx="1")
    d = date(2026, 6, 1)
    while d <= HOJE:   # gasto variável: R$ 30 por dia, fixo, no cartão (caixinha variável)
        add(d, f"COMPRA DIA {d.day} LOJA{d.day}", -30.0, conta=CARD, cx="2")
        d += timedelta(days=1)
    add(date(2026, 12, 20), "CELULAR 2/10", -100.0, conta=CARD, cx="2")   # parcela já lançada, futura
    return {
        "transacao": tr,
        "conta": [{"id_externo": BANK, "nome": "Banco", "tipo": "BANK"}, {"id_externo": CARD, "nome": "Cartão", "tipo": "CREDIT"}],
        "saldo_snapshot": [{"conta_id_externo": BANK, "extraido_em": "x", "saldo": 5000.0}],
        "caixinha": [{"id_externo": "1", "nome": "Fixos", "tipo_fonte": "SPENDING", "meta_pct": 10},
                     {"id_externo": "2", "nome": "Livre", "tipo_fonte": "SPENDING", "meta_pct": 20}],
        "categoria": [{"id_externo": "9", "nome": "Geral"}],
        "decisao": [{"id": "d1", "tipo": "significado_caixinha", "alvo": "Fixos", "valor_json": '{"natureza":"fixo"}', "ativa": "SIM"},
                    {"id": "d2", "tipo": "significado_caixinha", "alvo": "Livre", "valor_json": '{"natureza":"variavel"}', "ativa": "SIM"}],
        "premissa": [{"chave": "reserva_minima_brl", "valor": "0"}, {"chave": "cartao_dia_fechamento", "valor": "16"},
                     {"chave": "cartao_dia_pagamento", "valor": "16"}],
        "fatura": [], "previsao": [],
    }


def gravar(dados: dict, pasta) -> None:
    for aba, linhas in dados.items():
        if aba in ABAS and linhas:
            m = para_matriz(aba, linhas)
        else:
            cab = list(linhas[0]) if linhas else []
            m = [cab] + [[l.get(k, "") for k in cab] for l in linhas] if linhas else []
        Path(pasta, f"{aba}.json").write_text(json.dumps(m, default=str))
