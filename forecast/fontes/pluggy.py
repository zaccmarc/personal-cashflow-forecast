"""Adaptador de leitura do Meu Pluggy (Open Finance), alternativa ao AUVP.

Segurança: só leitura. Fora o login (POST /auth), só GET, e só nos caminhos da lista branca.
As credenciais vêm de PLUGGY_CLIENT_ID e PLUGGY_CLIENT_SECRET; nunca ficam em arquivo.
Saída no mesmo formato de linha da aba `transacao` (fonte "pluggy"), então o resto do motor não muda.
"""
from __future__ import annotations
import json, os, re, urllib.error, urllib.parse, urllib.request
from collections import Counter
from datetime import date

BASE = "https://api.pluggy.ai"
LEITURA = ("/items/", "/accounts", "/v2/transactions", "/bills")   # /transactions (v1) devolve 410
_PARCELA = re.compile(r"\d{1,2}\s*/\s*\d{1,2}")


class ClientePluggy:
    def __init__(self, base: str = BASE):
        self.base, self._chave = base, None

    def _http(self, caminho: str, metodo: str = "GET", corpo: dict | None = None):
        cab = {"accept": "application/json", "content-type": "application/json"}
        if self._chave:
            cab["X-API-KEY"] = self._chave
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(self.base + caminho, dados, cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            dica = {400: "pedido recusado: confira o itemId", 401: "credencial recusada: gere um novo Client Secret",
                    403: "sem permissão para este item", 404: "item ou conta não encontrado: confira o itemId"}.get(e.code, "erro do Pluggy")
            raise RuntimeError(f"Pluggy respondeu HTTP {e.code} em {caminho.split('?')[0]}: {dica}") from None

    def entrar(self):
        faltam = [v for v in ("PLUGGY_CLIENT_ID", "PLUGGY_CLIENT_SECRET") if not os.environ.get(v)]
        if faltam:
            raise RuntimeError(f"faltam as variáveis de ambiente {', '.join(faltam)} (veja `onboarding --fonte pluggy`; "
                               "elas só existem em sessões abertas depois de definidas)")
        self._chave = self._http("/auth", "POST", {"clientId": os.environ["PLUGGY_CLIENT_ID"],
                                                     "clientSecret": os.environ["PLUGGY_CLIENT_SECRET"]})["apiKey"]

    def ler(self, caminho: str):
        if not caminho.startswith(LEITURA):
            raise PermissionError(f"{caminho} não está na lista branca de leitura")
        if not self._chave:
            self.entrar()
        return self._http(caminho)

    def contas(self, item_id: str) -> list[dict]:
        return self.ler("/accounts?" + urllib.parse.urlencode({"itemId": item_id}))["results"]

    def transacoes(self, conta_id: str, de: date, ate: date) -> list[dict]:
        q, saida = "?" + urllib.parse.urlencode({"accountId": conta_id, "dateFrom": de, "dateTo": ate}), []
        while q:
            r = self.ler("/v2/transactions" + q)
            saida += r.get("results", [])
            q = r.get("next") or ""   # `next` vem como query string relativa
        return saida


def normalizar_transacao(t: dict) -> dict:
    """Um item bruto do Pluggy -> uma linha do esquema `transacao`.

    Sinal: pelo campo `type` (CREDIT entra, DEBIT sai), igual para conta e cartão.
    Parcela: se o Pluggy informa N de M e a descrição ainda não traz 'N/M', acrescenta, para o motor de parcelas reconhecer.
    """
    cm = t.get("creditCardMetadata") or {}
    desc = (t.get("description") or t.get("descriptionRaw") or "").strip()
    n, total = cm.get("installmentNumber"), cm.get("totalInstallments")
    if n and total and total > 1 and not _PARCELA.search(desc):
        desc = f"{desc} {n}/{total}"
    v = abs(float(t["amount"]))
    return {
        "fonte": "pluggy", "id_externo": str(t["id"]), "conta_id_externo": str(t.get("accountId") or ""),
        "data": str(t["date"])[:10], "descricao": desc, "valor": v if t.get("type") == "CREDIT" else -v,
        "tipo": (t.get("type") or "").lower(), "interna": 0, "ignorada": 0,
        "mes_referencia": cm.get("billForecastDate") or "", "categoria_id": str(t.get("categoryId") or ""),
        "caixinha_id": "", "tags": "pendente" if t.get("status") == "PENDING" else "",
    }


def comparar(pluggy: list[dict], auvp: list[dict], de: str, ate: str) -> dict:
    """Compara por data e valor (com sinal) no período. Devolve contagens e o que sobra de cada lado."""
    pegar = lambda ls: [(str(l["data"])[:10], round(float(l["valor"]), 2)) for l in ls if de <= str(l["data"])[:10] <= ate]
    p, a = Counter(pegar(pluggy)), Counter(pegar(auvp))
    so_p, so_a = p - a, a - p
    return {"periodo": [de, ate], "pluggy": sum(p.values()), "auvp": sum(a.values()),
            "iguais": sum((p & a).values()), "so_no_pluggy": sorted(so_p.elements()), "so_no_auvp": sorted(so_a.elements())}


def ler_pluggy(cliente, itens: list[str], de: date, ate: date) -> dict:
    """Leitura (só GET): contas com saldo e transações de cada uma. Devolve o bruto, sem regra de negócio."""
    contas, tx = [], {}
    for item in itens:
        for c in cliente.contas(item):
            contas.append(c)
            tx[c["id"]] = cliente.transacoes(c["id"], de, ate)
    return {"contas": contas, "transacoes": tx}


def dados_pluggy(base: dict, bruto: dict, agora: str, parear_auvp: bool = False) -> dict:
    """Monta as abas que o motor lê, com contas, saldos e transações vindos do Pluggy.

    Do `base` (planilha) vêm só as regras do usuário: caixinhas, categorias, decisões e premissas.
    O Pluggy não informa a caixinha: quem diz é o usuário (decisões `caixinha_transacao` e `mapeamento_categoria`).
    Só com `parear_auvp=True` (quem também tem AUVP, para comparar) cada transação herda caixinha, `interna` e as
    decisões `ignorar_transacao` da transação do AUVP que casa por data e valor. Nada é gravado.
    """
    tipo = {"BANK": "BANK", "CREDIT": "CREDIT"}
    contas = [{"fonte": "pluggy", "id_externo": c["id"], "nome": c.get("name") or "", "tipo": tipo.get(c["type"], c["type"]),
               "subtipo": c.get("subtype") or ""} for c in bruto["contas"]]
    pares: dict = {}
    for l in (base["transacao"] if parear_auvp else []):
        pares.setdefault((str(l["data"])[:10], round(float(l["valor"]), 2)), []).append(l)
    ignorar = {str(d["alvo"]): d for d in _ler_ignorar(base)}
    linhas, trocas = [], {}
    for t in (x for ts in bruto["transacoes"].values() for x in ts):
        l = normalizar_transacao(t)
        l["visto_primeira_vez"] = l["visto_ultima_vez"] = agora
        cands = pares.get((l["data"], round(l["valor"], 2))) if parear_auvp else None
        if cands:
            m = cands.pop(0)
            l["caixinha_id"], l["interna"] = m.get("caixinha_id", ""), int(m.get("interna") or 0)
            if str(m["id_externo"]) in ignorar:
                trocas[str(m["id_externo"])] = l["id_externo"]
        linhas.append(l)
    decisao = [dict(d, alvo=trocas.get(str(d.get("alvo")), d.get("alvo"))) if d.get("tipo") == "ignorar_transacao" else d
               for d in base.get("decisao", [])]
    saldos = [{"conta_id_externo": c["id"], "extraido_em": agora, "saldo": c.get("balance") or 0} for c in bruto["contas"]]
    cats = {l["categoria_id"]: (t.get("category") or l["categoria_id"]) for l, t in
            zip(linhas, (x for ts in bruto["transacoes"].values() for x in ts)) if l["categoria_id"]}
    categorias = [{"fonte": "pluggy", "id_externo": i, "nome": n} for i, n in sorted(cats.items())]
    from ..decisoes import aplicar_mapeamento
    return aplicar_mapeamento({**base, "transacao": linhas, "conta": contas, "saldo_snapshot": saldos, "fatura": [],
                               "categoria": categorias, "decisao": decisao})


def _ler_ignorar(base: dict) -> list[dict]:
    from ..decisoes import ler_decisoes
    return [d for d in ler_decisoes(base.get("decisao", [])) if d.get("tipo") == "ignorar_transacao"]


def normalizar_pluggy(bruto: dict, ts: str) -> dict[str, list[dict]]:
    """Bruto do Pluggy -> as abas da planilha (mesmo esquema do AUVP, `fonte = pluggy`). Sem caixinha: quem diz é o usuário."""
    todas = [t for ts_ in bruto["transacoes"].values() for t in ts_]
    linhas = []
    for t in todas:
        l = normalizar_transacao(t)
        l["visto_primeira_vez"] = l["visto_ultima_vez"] = ts
        linhas.append(l)
    cats = {l["categoria_id"]: t.get("category") or l["categoria_id"] for l, t in zip(linhas, todas) if l["categoria_id"]}
    return {
        "transacao": linhas,
        "conta": [{"fonte": "pluggy", "id_externo": c["id"], "nome": c.get("name") or "", "tipo": c["type"],
                   "subtipo": c.get("subtype") or ""} for c in bruto["contas"]],
        "categoria": [{"fonte": "pluggy", "id_externo": i, "nome": n} for i, n in sorted(cats.items())],
        "caixinha": [], "fatura": [],
        "saldo_snapshot": [{"conta_id_externo": c["id"], "extraido_em": ts, "saldo": c.get("balance") or 0} for c in bruto["contas"]],
    }
