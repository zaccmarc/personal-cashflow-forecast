"""Pipeline ponta a ponta: extração -> bruto -> normalização -> planilha -> (leitura) -> motor.

Cada etapa é uma função pura sobre dados em memória; quem grava/lê a planilha é a camada de
armazenamento (conector do Drive hoje, API do Google depois). Nada de dado real fica no repositório.
"""
from __future__ import annotations
import hashlib, json
from datetime import date, datetime, timezone
from .extrair import normalizar_transacao

ABAS = {
    "transacao": ["fonte", "id_externo", "conta_id_externo", "data", "descricao", "valor", "tipo", "interna",
                  "ignorada", "mes_referencia", "categoria_id", "caixinha_id", "tags",
                  "visto_primeira_vez", "visto_ultima_vez"],
    "conta": ["fonte", "id_externo", "nome", "tipo", "subtipo"],
    "categoria": ["fonte", "id_externo", "nome"],
    "caixinha": ["fonte", "id_externo", "nome", "tipo_fonte", "meta_pct"],
    "saldo_snapshot": ["conta_id_externo", "extraido_em", "saldo"],
    "fatura": ["fonte", "id_externo", "conta_id_externo", "vencimento", "total", "status", "pago_em", "fechamento"],
    "raw_extracao": ["id", "fonte", "ferramenta", "parametros_json", "extraido_em", "hash"],
}

# Abas de edição/controle do usuário: o código lê, mas não as grava em lote.
ABAS_USUARIO = {
    "decisao": ["id", "criada_em", "tipo", "alvo", "valor_json", "ativa", "nota"],
    "premissa": ["chave", "valor", "atualizada_em", "nota"],
    "previsao": ["gerada_em", "metodo", "data_alvo", "horizonte_dias", "filtro_json", "saldo_projetado",
                 "posso_gastar_dia", "premissas_json", "realizado"],
    "compra": ["id", "criada_em", "nome", "valor", "caixinha", "forma", "parcelas", "data", "status", "comprada_em",
               "transacao_id", "descartadas", "nota"],
    # VR (cartão de benefício), extração manual: fica fora do caixa e nunca se mistura com `transacao`
    "vr_transacao": ["id_externo", "secao", "data", "descricao", "valor", "tipo", "visto_primeira_vez"],
}

# Aba calculada: regravada inteira a cada atualização, ninguém digita nela.
ABAS_CALCULADAS = {
    "orcamento_mensal": ["mes", "caixinha", "meta_pct", "renda", "orcamento", "gasto", "sobra", "situacao", "atualizado_em"],
}


def meses(de: date, ate: date) -> list[str]:
    out, a, m = [], de.year, de.month
    while (a, m) <= (ate.year, ate.month):
        out.append(f"{m:02d}-{a}")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


# 1) EXTRAÇÃO + BRUTO: só leituras da lista branca; cada resposta vira uma linha em raw_extracao
def extrair_bruto(cliente, de: date, ate: date, agora: datetime | None = None) -> tuple[dict, list[dict]]:
    agora = agora or datetime.now(timezone.utc)
    ts = agora.isoformat(timespec="seconds")
    bruto, log = {}, []

    def reg(nome, params, payload):
        txt = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        log.append({"id": f"{ts}|{nome}|{json.dumps(params, sort_keys=True)}", "fonte": "auvp", "ferramenta": nome,
                    "parametros_json": json.dumps(params, sort_keys=True), "extraido_em": ts,
                    "hash": hashlib.sha256(txt.encode()).hexdigest()[:16]})
        return payload

    bruto["contas"] = reg("listar_contas", {}, cliente.ler("listar_contas"))["contas"]
    bruto["categorias"] = reg("listar_categorias", {}, cliente.ler("listar_categorias"))["categories"]
    bruto["transacoes"] = reg("listar_transacoes", {"de": str(de), "ate": str(ate)}, cliente.transacoes(de, ate))
    bruto["orcamentos"] = {m: reg("listar_orcamentos", {"mes": m}, cliente.ler("listar_orcamentos", mes=m))
                           for m in meses(de, ate)}
    bruto["faturas"] = {}
    for c in bruto["contas"]:
        if c.get("tipo") == "CREDIT":
            r = reg("listar_faturas", {"contaExternaId": c["idExterno"]},
                    cliente.ler("listar_faturas", contaExternaId=c["idExterno"]))
            bruto["faturas"][c["idExterno"]] = r.get("faturas", [])
    bruto["_ts"] = ts
    return bruto, log


# 2) NORMALIZAÇÃO: esquema único, sem regra de negócio
def normalizar(bruto: dict) -> dict[str, list[dict]]:
    ts = bruto["_ts"]
    nome_para_id = {c["nome"]: c["idExterno"] for c in bruto["contas"]}
    caixinha_de = {}
    caixinhas = {}
    for m, o in bruto["orcamentos"].items():
        for b in o["orcamentos"]["resume"]:
            caixinhas[str(b["id"])] = {"fonte": "auvp", "id_externo": str(b["id"]), "nome": b["name"],
                                       "tipo_fonte": b["kind"], "meta_pct": b["goal"]}
            for t in b["transactions"]:
                caixinha_de[str(t["id"])] = str(b["id"])
    tr = []
    for t in bruto["transacoes"]:
        l = normalizar_transacao(t)
        l["conta_id_externo"] = nome_para_id.get(l["conta_id_externo"], l["conta_id_externo"])
        l["caixinha_id"] = caixinha_de.get(l["id_externo"], "")
        l["visto_primeira_vez"] = l["visto_ultima_vez"] = ts
        tr.append(l)
    fat = [{"fonte": "auvp", "id_externo": f["external_id"], "conta_id_externo": cid, "vencimento": f["due_date"][:10],
            "total": float(f["total_amount"]), "status": f["status"], "pago_em": (f.get("paid_at") or "")[:10],
            "fechamento": (f.get("close_date") or "")[:10]}
           for cid, fs in bruto["faturas"].items() for f in fs]
    return {
        "transacao": tr,
        "conta": [{"fonte": "auvp", "id_externo": c["idExterno"], "nome": c["nome"], "tipo": c["tipo"],
                   "subtipo": c["subtipo"]} for c in bruto["contas"]],
        "categoria": [{"fonte": "auvp", "id_externo": str(c["category_id"]), "nome": c["description"]}
                      for c in bruto["categorias"]],
        "caixinha": list(caixinhas.values()),
        "saldo_snapshot": [{"conta_id_externo": c["idExterno"], "extraido_em": ts, "saldo": c["saldo"]}
                           for c in bruto["contas"]],
        "fatura": fat,
    }


# 3) PLANILHA: tabela <-> matriz (cabeçalho + linhas), o que o conector grava e lê
def para_matriz(aba: str, linhas: list[dict]) -> list[list]:
    cab = ABAS[aba]
    return [cab] + [[l.get(k, "") for k in cab] for l in linhas]


def de_matriz(aba: str, matriz: list[list]) -> list[dict]:
    """Matriz da planilha -> linhas. O apóstrofo à frente do texto é só o marcador de "texto" do Sheets, não faz parte do valor."""
    cab = matriz[0]
    limpa = lambda v: v[1:] if isinstance(v, str) and v.startswith("'") else v
    # o conector pode devolver id, nome de loja ou chave de decisão como número (123.0): sem isto, a mesma transação pareceria nova na extração seguinte
    ident = lambda k, v: str(int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == int(v) and str(k).endswith(("id_externo", "_id", "descricao", "chave")) else v
    return [{k: ident(k, v) for k, v in zip(cab, [limpa(v) for v in r] + [""] * (len(cab) - len(r)))} for r in matriz[1:]]


_DATAS = {"data", "mes_referencia", "visto_primeira_vez", "visto_ultima_vez", "vencimento", "pago_em", "fechamento",
          "extraido_em", "data_alvo", "gerada_em", "criada_em", "comprada_em", "mes", "atualizado_em", "informado_em"}


def para_celulas(aba: str, linhas: list[dict]) -> list[list]:
    """Linhas prontas para o conector gravar: datas como texto (apóstrofo), nada vira fórmula."""
    cab, out = (ABAS | ABAS_USUARIO | ABAS_CALCULADAS)[aba], []
    for l in linhas:
        r = []
        for k in cab:
            v = l.get(k, "")
            if k in _DATAS and v != "":
                v = "'" + str(v)[:10 if k not in ("extraido_em", "gerada_em") else 25]
            elif isinstance(v, str) and v != "" and v[0] in "=+-@":
                v = "'" + v
            r.append(v)
        out.append(r)
    return out


def ultimos_saldos(snapshots: list[dict]) -> dict[str, dict]:
    """O snapshot só acrescenta linhas; vale o mais recente de cada conta (somar todos triplicaria o saldo)."""
    ultimo: dict[str, dict] = {}
    for s in snapshots:
        c = s["conta_id_externo"]
        if c not in ultimo or str(s["extraido_em"]) >= str(ultimo[c]["extraido_em"]):
            ultimo[c] = s
    return ultimo
