"""Camada 5: premissas e decisões do usuário, lidas das abas `premissa` e `decisao` e aplicadas na leitura.

Nada aqui grava: quem muda uma definição é o usuário (ou o Claude, a pedido, pela skill de definições).
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from .modelos import Compromisso
from .normalizacao import chave_descricao

PADRAO = {
    "horizonte_dias": 61, "janela_regra_de_tres_dias": 90, "janela_media_longa_dias": 180,
    "reserva_minima_brl": 0.0, "meta_poupanca_mensal_brl": 0.0, "cartao_dia_fechamento": 16,
    "cartao_dia_pagamento": 16, "cartao_conta_no_dia_da_compra": True, "recorrentes_meses": 6,
    "sem_caixinha_e_variavel": True, "fonte_ativa": "", "plano_meses": 6, "plano_livre_mensal_brl": 0,
    "plano_livre_inicio": "",
}
NATUREZAS = {"fixo", "variavel", "poupanca", "quitacao", "ignorar"}
PADRAO_FONTE = {"SPENDING": "variavel", "SAVINGS": "poupanca"}   # o que o AUVP diz, sempre "não confirmado"


def _valor(v):
    s = str(v).strip()
    if s.upper() in ("SIM", "TRUE"):
        return True
    if s.upper() in ("NAO", "NÃO", "FALSE"):
        return False
    try:
        return int(s) if s.lstrip("-").isdigit() else float(s.replace(",", "."))
    except ValueError:
        return s


def ler_premissas(linhas: list[dict]) -> dict:
    p = dict(PADRAO)
    for l in linhas:
        if l.get("chave"):
            p[l["chave"]] = _valor(l.get("valor", ""))
    return p


def ler_decisoes(linhas: list[dict]) -> list[dict]:
    """Só as ativas; valor_json já convertido."""
    out = []
    for l in linhas:
        if str(l.get("ativa", "")).strip().upper() not in ("SIM", "TRUE", "1"):
            continue
        try:
            v = json.loads(l.get("valor_json") or "{}")
        except json.JSONDecodeError:
            v = {}
        out.append({**l, "valor": v})
    return out


def naturezas(caixinhas: list[dict], decisoes: list[dict]) -> tuple[dict, dict]:
    """(caixinha_id -> natureza, caixinha_id -> 'definida'|'padrão, não confirmado')."""
    por_nome = {c["nome"].strip().lower(): str(c["id_externo"]) for c in caixinhas}
    nat = {str(c["id_externo"]): PADRAO_FONTE.get(c.get("tipo_fonte"), "variavel") for c in caixinhas}
    origem = {k: "padrão do AUVP, não confirmado" for k in nat}
    for d in decisoes:
        if d.get("tipo") != "significado_caixinha":
            continue
        alvo = str(d["alvo"]).strip()
        cid = por_nome.get(alvo.lower(), alvo)
        n = d["valor"].get("natureza")
        if cid in nat and n in NATUREZAS:
            nat[cid], origem[cid] = n, "definida por você"
    return nat, origem


def ids_ignorados(decisoes: list[dict]) -> set[str]:
    return {str(d["alvo"]) for d in decisoes if d.get("tipo") == "ignorar_transacao"}


def recorrentes_manuais(decisoes: list[dict]) -> list[dict]:
    """Saídas ou entradas que o usuário declarou recorrentes (o detector não pega: valor ou dia irregular). `forma` = cartao faz sair
    na fatura; `texto` é o trecho que aparece no extrato, quando a descrição é outra."""
    return [{"descricao": d["valor"].get("descricao", d["alvo"]), "valor": float(d["valor"]["valor"]),
             "dia": int(d["valor"]["dia"]), "cartao": str(d["valor"].get("forma", "")).lower() == "cartao",
             "texto": chave_descricao(str(d["valor"].get("texto") or d["valor"].get("descricao", d["alvo"])))} for d in decisoes
            if d.get("tipo") == "recorrente_manual" and d["valor"].get("valor") and d["valor"].get("dia")]


def recorrentes_ignorados(decisoes: list[dict]) -> list[str]:
    """`ignorar_recorrente` (alvo = trecho da descrição): repetiu por acaso e não vai se repetir."""
    return [k for d in decisoes if d.get("tipo") == "ignorar_recorrente" and (k := chave_descricao(str(d["alvo"])))]


def apelidos(decisoes: list[dict]) -> list[tuple[str, str]]:
    """`apelidos` (valor {"trecho da descrição": "nome para mostrar"}): só muda o rótulo, nunca o cálculo."""
    return [(str(k).strip().lower(), str(v)) for d in decisoes if d.get("tipo") == "apelidos" for k, v in d["valor"].items() if str(k).strip()]


def eventos_decididos(decisoes: list[dict], hoje: date | None = None, fim: date | None = None
                      ) -> tuple[list[Compromisso], list[str]]:
    """Eventos futuros que o usuário já decidiu (data e valor definidos) e avisos do que ficou pendente."""
    eventos, avisos = [], []
    if hoje and fim:
        for r in recorrentes_manuais(decisoes):
            a, m = hoje.year, hoje.month
            while (a, m) <= (fim.year, fim.month):
                d = date(a, m, min(r["dia"], 28))
                if hoje < d <= fim:
                    eventos.append(Compromisso(d, r["descricao"], r["valor"], "decisao_cartao" if r["cartao"] else "decisao"))
                a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    for d in decisoes:
        v = d["valor"]
        if d.get("tipo") == "evento_futuro" and v.get("data"):
            eventos.append(Compromisso(date.fromisoformat(v["data"]), v.get("descricao", d["alvo"]),
                                       float(v["valor"]), "decisao"))
        elif d.get("tipo") == "quitacao_plano":
            if v.get("dia_pagamento") and v.get("mes_pagamento") and v.get("pagamento_planejado_brl"):
                dia = date.fromisoformat(f"{v['mes_pagamento']}-{int(v['dia_pagamento']):02d}")
                eventos.append(Compromisso(dia, f"quitação {d['alvo']}", -float(v["pagamento_planejado_brl"]), "decisao"))
            elif v.get("pagamento_planejado_brl"):
                avisos.append(f"Quitação '{d['alvo']}': pagamento de R$ {v['pagamento_planejado_brl']:,.2f} sem dia definido, "
                              "não entrou no cálculo. Use o cenário para simular.")
    return eventos, avisos


def aplicar_fonte(dados: dict) -> dict:
    """Premissa `fonte_ativa` (auvp, pluggy, manual): a planilha pode guardar linhas de mais de uma fonte, mas só a ativa entra
    no cálculo (senão a mesma compra contaria duas vezes). Vazia = tudo entra, como antes."""
    ativa = str(ler_premissas(dados.get("premissa", [])).get("fonte_ativa") or "").strip().lower()
    if not ativa:
        return dados
    contas = [c for c in dados.get("conta", []) if str(c.get("fonte", "")).lower() == ativa]
    ids = {str(c["id_externo"]) for c in contas}
    return {**dados, "conta": contas,
            "transacao": [t for t in dados["transacao"] if str(t.get("fonte", "")).lower() == ativa],
            "saldo_snapshot": [s for s in dados.get("saldo_snapshot", []) if str(s["conta_id_externo"]) in ids]}


def aplicar_mapeamento(dados: dict) -> dict:
    """Caixinha dita pelo usuário, na ordem de força:
    1. `caixinha_transacao` (alvo = id_externo da transação, valor {"caixinha": nome}): vale mesmo que a fonte traga outra;
    2. `mapeamento_categoria` (alvo = id ou nome da categoria, valor {"caixinha": nome}): só onde ainda não há caixinha.
    Sem nenhuma dessas decisões devolve `dados` intacto (o fluxo atual não muda)."""
    dec = ler_decisoes(dados.get("decisao", []))
    mapas = [d for d in dec if d.get("tipo") == "mapeamento_categoria"]
    unicas = [d for d in dec if d.get("tipo") == "caixinha_transacao"]
    if not mapas and not unicas:
        return dados
    cx = {str(c["nome"]).strip().lower(): str(c["id_externo"]) for c in dados.get("caixinha", [])}
    cat = {str(c["nome"]).strip().lower(): str(c["id_externo"]) for c in dados.get("categoria", [])}
    alvo = {}
    for d in mapas:
        c_id = cat.get(str(d["alvo"]).strip().lower(), str(d["alvo"]))
        k = cx.get(str(d["valor"].get("caixinha", "")).strip().lower())
        if k:
            alvo[c_id] = k
    por_id = {}
    for d in unicas:   # a última decisão da lista vale
        nome = str(d["valor"].get("caixinha", "")).strip().lower()
        if nome in ("", "nenhuma", "sem caixinha"):
            por_id[str(d["alvo"])] = ""
        elif nome in cx:
            por_id[str(d["alvo"])] = cx[nome]
    def nova(t):
        i = str(t.get("id_externo"))
        if i in por_id:
            return {**t, "caixinha_id": por_id[i]}
        if not str(t.get("caixinha_id") or "") and str(t.get("categoria_id")) in alvo:
            return {**t, "caixinha_id": alvo[str(t.get("categoria_id"))]}
        return t
    return {**dados, "transacao": [nova(t) for t in dados["transacao"]]}
