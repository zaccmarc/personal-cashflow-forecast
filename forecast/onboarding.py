"""Onboarding do agente: o que falta configurar e modelos de caixinhas (padrões da literatura).

Só lê. Nada aqui grava na planilha nem muda o cálculo; tudo é sugestão, até o usuário confirmar.
"""
from __future__ import annotations
from datetime import date
from .decisoes import PADRAO, ler_premissas, ler_decisoes, naturezas

# Percentuais clássicos de cada método; são ponto de partida, a decisão é do usuário.
MODELOS = {
    "50-30-20": {
        "fonte": "Warren e Tyagi, All Your Worth (2005)",
        "caixinhas": [("Necessidades", 50, "fixo"), ("Desejos", 30, "variavel"), ("Poupança e dívidas", 20, "poupanca")],
    },
    "6-potes": {
        "fonte": "T. Harv Eker, Secrets of the Millionaire Mind (2005), os seis potes",
        "caixinhas": [("Necessidades", 55, "fixo"), ("Liberdade financeira", 10, "poupanca"), ("Educação", 10, "variavel"),
                      ("Poupança de longo prazo", 10, "poupanca"), ("Lazer", 10, "variavel"), ("Doação", 5, "variavel")],
    },
}

PERGUNTAS = {
    "reserva_minima_brl": "Qual saldo mínimo você quer manter na conta, mesmo no pior dia? (padrão 0)",
    "cartao_dia_fechamento": "Em que dia do mês a fatura do cartão fecha?",
    "cartao_dia_pagamento": "Em que dia a fatura é paga?",
    "janela_regra_de_tres_dias": "Quantos dias de histórico usar para a média do gasto variável? (padrão 90)",
    "janela_regressao_semanas": "Quantas semanas usar na tendência do gasto variável? (padrão 12)",
}


def linhas_modelo(nome: str) -> dict:
    """Linhas prontas para `caixinha` e `decisao` (significado_caixinha) de um modelo. Não grava nada."""
    m = MODELOS[nome]
    caixinhas, decisoes = [], []
    for i, (n, pct, nat) in enumerate(m["caixinhas"], 1):
        caixinhas.append({"fonte": "manual", "id_externo": f"m{i}", "nome": n, "tipo_fonte": "", "meta_pct": pct})
        decisoes.append({"id": f"onb-{nome}-{i}", "tipo": "significado_caixinha", "alvo": n,
                         "valor_json": '{"natureza":"%s"}' % nat, "ativa": "SIM",
                         "nota": f"sugestão do modelo {nome} ({m['fonte']}); não confirmado"})
    return {"modelo": nome, "fonte": m["fonte"], "caixinha": caixinhas, "decisao": decisoes}


def pendencias(dados: dict, hoje: date) -> list[dict]:
    """O que ainda não foi configurado, na ordem em que vale perguntar."""
    out = []
    if not dados.get("saldo_snapshot"):
        out.append({"id": "saldo", "bloqueia": True, "pergunta": "Sem saldo das contas: rode a extração antes de configurar."})
    datas = [str(t["data"])[:10] for t in dados.get("transacao", []) if t.get("data")]
    dias = (hoje - date.fromisoformat(min(datas))).days if datas else 0
    if dias < 150:
        out.append({"id": "historico", "bloqueia": False,
                    "pergunta": f"Histórico de {dias} dias; o ideal é 6 meses ou mais para detectar recorrentes."})
    definidas = {l["chave"] for l in dados.get("premissa", []) if l.get("chave") and str(l.get("valor", "")) != ""}
    for k, perg in PERGUNTAS.items():
        if k not in definidas:
            out.append({"id": f"premissa:{k}", "bloqueia": False, "pergunta": perg, "padrao": PADRAO.get(k),
                        "grava_em": "premissa"})
    cx = dados.get("caixinha", [])
    dec = ler_decisoes(dados.get("decisao", []))
    if not cx:
        out.append({"id": "caixinhas", "bloqueia": False, "grava_em": "caixinha e decisao",
                    "pergunta": "Você não tem caixinhas. Quer partir de um modelo da literatura ou montar as suas?",
                    "modelos": {k: [c[0] for c in v["caixinhas"]] for k, v in MODELOS.items()}})
    else:
        _, origem = naturezas(cx, dec)
        sem = [c["nome"] for c in cx if origem.get(str(c["id_externo"]), "").startswith("padrão")]
        if sem:
            out.append({"id": "naturezas", "bloqueia": False, "grava_em": "decisao",
                        "pergunta": "Cada caixinha abaixo é fixa, variável, poupança, quitação ou fica fora do cálculo?",
                        "caixinhas": sem})
        mapeadas = {str(d["alvo"]).strip().lower() for d in dec if d.get("tipo") == "mapeamento_categoria"}
        nomes = {str(c["id_externo"]): str(c["nome"]) for c in dados.get("categoria", [])}
        sem_cx = {}
        for t in dados.get("transacao", []):
            if not str(t.get("caixinha_id") or "") and not int(t.get("interna") or 0):
                n = nomes.get(str(t.get("categoria_id")), str(t.get("categoria_id")))
                if n.strip().lower() not in mapeadas:
                    sem_cx[n] = sem_cx.get(n, 0) + 1
        if sem_cx:
            out.append({"id": "mapeamento", "bloqueia": False, "grava_em": "decisao (mapeamento_categoria)",
                        "pergunta": "Em que caixinha entra cada categoria abaixo? (transações sem caixinha entram no variável)",
                        "categorias_sem_caixinha": dict(sorted(sem_cx.items(), key=lambda x: -x[1])[:15])})
    return out
