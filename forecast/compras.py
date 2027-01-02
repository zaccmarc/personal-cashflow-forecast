"""Base sem digitação: lista de compras futuras (aba `compra`), baixa pelo extrato e orçamento por mês e caixinha (aba `orcamento_mensal`).

A lista guarda a intenção do usuário, que nenhum banco conhece; tudo o mais (gasto, renda, orçamento e a compra feita) sai das
transações. Nada aqui grava: os comandos devolvem as células prontas para o conector.
"""
from __future__ import annotations
import re, unicodedata
from datetime import date, timedelta
from .decisoes import ids_ignorados, ler_decisoes
from .pipeline import para_celulas
from .variavel import PAGAMENTOS

FORMAS = ("debito", "cartao", "parcelado")
_N_DE_M = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*$")


def _data(v) -> str:
    s = str(v or "").strip()[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return ""


def _num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        pass
    try:   # planilha em português: "R$ 1.234,56"
        return float(str(v).replace("R$", "").replace(".", "").replace(",", ".").strip())
    except ValueError:
        return 0.0


def ler_compras(linhas: list[dict]) -> list[dict]:
    """Linhas da aba `compra`, limpas. Sem nome é ignorada; sem preço fica com valor 0 (aparece na lista, fora das contas); canceladas ficam fora."""
    out = []
    for i, l in enumerate(linhas):
        forma = str(l.get("forma") or "").strip().lower()
        status = str(l.get("status") or "").strip().lower()
        nome, valor = str(l.get("nome") or "").strip(), round(_num(l.get("valor")), 2)
        if not nome or valor < 0 or status == "cancelada":
            continue
        n = int(_num(l.get("parcelas")) or 1)
        out.append({"id": str(l.get("id") or f"linha{i + 2}"), "nome": nome, "valor": valor,
                    "caixinha": str(l.get("caixinha") or "").strip(), "forma": forma if forma in FORMAS else "debito",
                    "parcelas": min(max(n, 1), 24) if forma == "parcelado" else 1, "data": _data(l.get("data")),
                    "status": "comprada" if status == "comprada" else "planejada", "comprada_em": _data(l.get("comprada_em")),
                    "transacao_id": str(l.get("transacao_id") or "").strip(), "criada_em": _data(l.get("criada_em")),
                    "descartadas": {x for x in re.split(r"[;,\s]+", str(l.get("descartadas") or "")) if x},
                    "linha": i + 2})
    return out


def _palavras(s: str) -> set[str]:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return {p for p in re.findall(r"[a-z]{4,}", s)}


def _gastos(dados: dict, hoje: date) -> list[dict]:
    return [t for t in dados["transacao"] if float(t["valor"]) < 0 and _conta_no_orcamento(t)
            and str(t["data"])[:10] <= hoje.isoformat()]


def compras_a_sair(dados: dict, hoje: date) -> set[str]:
    """Ids das compras já feitas, há até 3 dias, que o extrato ainda não mostra: o dinheiro ainda está no saldo e vai sair."""
    compras = ler_compras(dados.get("compra", []))
    usadas = {c["transacao_id"] for c in compras if c["transacao_id"]}
    achadas, out = {b["id"] for b in baixas(dados, hoje)["baixas"]}, set()
    for c in compras:
        if c["status"] != "comprada" or c["transacao_id"] or not c["valor"] or not c["comprada_em"] or c["id"] in achadas:
            continue
        dia = date.fromisoformat(c["comprada_em"])
        if dia < hoje - timedelta(days=3):
            continue
        t = next((t for t in dados["transacao"] if str(t["id_externo"]) not in usadas and abs((date.fromisoformat(str(t["data"])[:10]) - dia).days) <= 3
                  and abs(-float(t["valor"]) - c["valor"] / c["parcelas"]) <= 1), None)   # o valor já é o pago: só tolera centavos arredondados
        if t:
            usadas.add(str(t["id_externo"]))
        else:
            out.add(c["id"])
    return out


def baixas(dados: dict, hoje: date) -> dict:
    """Liga cada compra da lista à transação do banco. Dá baixa sozinho só quando há uma única candidata forte:
    mesma caixinha com valor até 2% diferente, ou nome da compra na descrição com valor até 15% diferente.
    Candidata mais fraca (valor até 10%), mais de uma, ou disputada por duas compras vira dúvida para o usuário."""
    cx = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    compras = ler_compras(dados.get("compra", []))
    usadas = {c["transacao_id"] for c in compras if c["transacao_id"]}
    gastos = [t for t in _gastos(dados, hoje) if str(t["id_externo"]) not in usadas]
    fortes, fracas = {}, {}
    for c in compras:
        if c["transacao_id"]:
            continue
        base = c["comprada_em"] if c["status"] == "comprada" and c["comprada_em"] else c["criada_em"]
        if not base:
            continue   # sem data de criação não dá para separar compra nova de gasto antigo
        de = (date.fromisoformat(base) - timedelta(days=3 if c["status"] == "comprada" else 0)).isoformat()
        for t in gastos:
            if str(t["data"])[:10] < de or str(t["id_externo"]) in c["descartadas"]:
                continue
            p = _N_DE_M.search(t["descricao"])
            if c["forma"] == "parcelado":
                if not p or int(p[1]) != 1 or int(p[2]) != c["parcelas"]:
                    continue
                total = -float(t["valor"]) * c["parcelas"]
            elif p:
                continue
            else:
                total = -float(t["valor"])
            dif = abs(total - c["valor"]) / c["valor"] if c["valor"] else 9.0
            mesma = cx.get(str(t.get("caixinha_id") or ""), "") == c["caixinha"] and c["caixinha"]
            nome = bool(_palavras(c["nome"]) & _palavras(t["descricao"]))
            if (mesma and dif <= 0.02) or (nome and dif <= 0.15):
                fortes.setdefault(c["id"], []).append(t)
            elif dif <= 0.10 or (nome and not c["valor"]):
                fracas.setdefault(c["id"], []).append(t)
    disputa: dict[str, int] = {}
    for ts in fortes.values():
        for t in ts:
            disputa[str(t["id_externo"])] = disputa.get(str(t["id_externo"]), 0) + 1
    ver = lambda t: {"transacao_id": str(t["id_externo"]), "data": str(t["data"])[:10], "descricao": t["descricao"],
                     "valor": -float(t["valor"]), "caixinha": cx.get(str(t.get("caixinha_id") or ""), "")}
    feitas, duvidas = [], []
    for c in compras:
        f = fortes.get(c["id"], [])
        if len(f) == 1 and disputa[str(f[0]["id_externo"])] == 1:
            feitas.append({"id": c["id"], "linha": c["linha"], "nome": c["nome"], "valor_planejado": c["valor"],
                           "gravar": {"status": "comprada", "comprada_em": str(f[0]["data"])[:10],
                                      "transacao_id": str(f[0]["id_externo"])}, "transacao": ver(f[0])})
        elif f or fracas.get(c["id"]):
            duvidas.append({"id": c["id"], "linha": c["linha"], "nome": c["nome"], "valor_planejado": c["valor"],
                            "candidatas": [ver(t) for t in (f + fracas.get(c["id"], []))[:5]]})
    return {"baixas": feitas, "duvidas": duvidas}


def _conta_no_orcamento(t: dict) -> bool:
    """Fora: transferência entre contas próprias, pagamento de fatura e o que a fonte marcou como desconsiderado."""
    d = t["descricao"].strip().lower()
    return not (int(t.get("interna") or 0) or int(t.get("ignorada") or 0) or d in PAGAMENTOS
                or d.startswith("transferência entre contas próprias"))


def resumo_mensal(dados: dict, hoje: date, eventos: list[dict] | None = None) -> dict:
    """{mês: {"renda", "gasto": {caixinha: valor}}}, mês do calendário. Renda = tudo que entrou mais as entradas ainda previstas
    (`eventos` do motor). Gasto = o que já está lançado, inclusive parcelas futuras do cartão."""
    cx = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    ign = ids_ignorados(ler_decisoes(dados.get("decisao", [])))
    out: dict[str, dict] = {}
    mes = lambda d: out.setdefault(str(d)[:7], {"renda": 0.0, "gasto": {}})
    for t in dados["transacao"]:
        if not _conta_no_orcamento(t) or str(t["id_externo"]) in ign:
            continue
        v, m = float(t["valor"]), mes(t["data"])
        if v > 0:
            m["renda"] += v
        else:
            c = cx.get(str(t.get("caixinha_id") or ""), "Sem caixinha")
            m["gasto"][c] = m["gasto"].get(c, 0.0) - v
    for e in eventos or []:
        if e["valor"] > 0 and e["data"] > hoje.isoformat():
            mes(e["data"])["renda"] += e["valor"]
    return {k: {"renda": round(v["renda"], 2), "gasto": {c: round(x, 2) for c, x in v["gasto"].items()}}
            for k, v in sorted(out.items())}


def primeiro_mes(dados: dict, hoje: date, meses: int = 6) -> str:
    """O mês mais antigo com histórico desde o começo (até o dia 5), no máximo `meses` contando o atual."""
    datas = [str(t["data"])[:10] for t in dados["transacao"] if _conta_no_orcamento(t)]
    n = hoje.year * 12 + hoje.month - 1
    ms = [f"{x // 12}-{x % 12 + 1:02d}" for x in range(n - meses + 1, n + 1)]
    return next((k for k in ms if datas and f"{k}-05" >= min(datas)), ms[-1])


def orcamento_mensal(dados: dict, hoje: date, eventos: list[dict] | None = None, meses: int = 6) -> list[dict]:
    """Uma linha por mês e caixinha, do mais antigo ao atual: renda, orçamento (% da caixinha), gasto e sobra."""
    meta = {c["nome"]: float(c.get("meta_pct") or 0) for c in dados["caixinha"]}
    h, r, ini, out = hoje.isoformat(), resumo_mensal(dados, hoje, eventos), primeiro_mes(dados, hoje, meses), []
    for k, m in r.items():
        if not ini <= k <= h[:7]:
            continue
        for nome in [*meta, "Sem caixinha"]:
            orc, gasto = m["renda"] * meta.get(nome, 0) / 100, m["gasto"].get(nome, 0.0)
            out.append({"mes": k, "caixinha": nome, "meta_pct": meta.get(nome, 0), "renda": m["renda"], "orcamento": round(orc, 2),
                        "gasto": gasto, "sobra": round(orc - gasto, 2),
                        "situacao": "em andamento" if k == h[:7] else "fechado", "atualizado_em": h})
    return out


def nova_compra(texto: str, dados: dict, hoje: date) -> dict:
    """NOME:VALOR:CAIXINHA[:FORMA[:PARCELAS[:DATA]]] -> linha da aba `compra` (VALOR vazio = preço a definir). ValueError explica o que faltou."""
    p = [x.strip() for x in texto.split(":")]
    if len(p) < 3:
        raise ValueError("use NOME:VALOR:CAIXINHA[:FORMA[:PARCELAS[:DATA]]]")
    nome, valor, caixinha, forma, parcelas, quando = (p + [""] * 6)[:6]
    nomes = {c["nome"].lower(): c["nome"] for c in dados["caixinha"]}
    forma = forma.lower() or "debito"
    if not nome or (valor and _num(valor) <= 0):
        raise ValueError("a compra precisa de nome, e o valor, quando houver, maior que zero")
    if caixinha.lower() not in nomes:
        raise ValueError(f"caixinha não encontrada; as que existem: {', '.join(nomes.values())}" if nomes else
                         "não há caixinhas ainda; configure-as antes (`onboarding`, skill onboarding-forecast)")
    if forma not in FORMAS:
        raise ValueError(f"formas: {', '.join(FORMAS)}")
    n = int(_num(parcelas) or 1)
    if forma == "parcelado" and not 2 <= n <= 24:
        raise ValueError("compra parcelada precisa do número de parcelas (2 a 24)")
    if quando and not _data(quando):
        raise ValueError("a data é AAAA-MM-DD")
    pref = f"c{hoje:%Y%m%d}-"
    seq = [int(str(l["id"])[len(pref):]) for l in dados.get("compra", [])
           if str(l.get("id", "")).startswith(pref) and str(l["id"])[len(pref):].isdigit()]
    return {"id": f"{pref}{max(seq, default=0) + 1}", "criada_em": hoje.isoformat(), "nome": nome, "valor": round(_num(valor), 2) if valor else "",
            "caixinha": nomes[caixinha.lower()], "forma": forma, "parcelas": n if forma == "parcelado" else 1,
            "data": _data(quando), "status": "planejada", "comprada_em": "", "transacao_id": "", "descartadas": "", "nota": ""}


def celulas_compra(linhas: list[dict]) -> list[list]:
    return para_celulas("compra", linhas)


def celulas_orcamento(linhas: list[dict]) -> list[list]:
    return para_celulas("orcamento_mensal", linhas)
