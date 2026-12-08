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
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"null")

    def entrar(self):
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
