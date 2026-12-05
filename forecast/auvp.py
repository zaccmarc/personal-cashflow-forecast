"""Adaptador de leitura do MCP da AUVP (JSON-RPC por HTTP).

Segurança: só as 8 ferramentas de leitura (lista branca). Ferramentas de escrita e as
genéricas (chamar_endpoint) são recusadas aqui, mesmo que a chave tenha permissão de escrita.
A credencial vem de AUVP_API_KEY ou é injetada pelo proxy do ambiente; nunca fica em arquivo.
"""
from __future__ import annotations
import json, os, time, urllib.error, urllib.request
from datetime import date
from .modelos import Transacao

URL = "https://financas-api.auvp.com.br/mcp"
LEITURA = frozenset({"listar_contas", "listar_transacoes", "listar_faturas", "listar_orcamentos",
                     "resumo_dashboard", "listar_categorias", "listar_tags", "saude_das_conexoes"})


class ClienteAUVP:
    def __init__(self, url: str = URL, pausa: float = 1.1):
        self.url, self.pausa, self._id = url, pausa, 0  # pausa ~1 req/s respeita 60 req/min

    def _post(self, metodo: str, params: dict | None = None) -> dict:
        self._id += 1
        corpo = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": metodo, "params": params or {}}).encode()
        cab = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
        if os.environ.get("AUVP_API_KEY"):
            cab["x-api-key"] = os.environ["AUVP_API_KEY"]
        req = urllib.request.Request(self.url, corpo, cab, method="POST")
        for tentativa in range(4):  # 429 e 5xx são passageiros: espera e tenta de novo
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    texto = r.read().decode()
                break
            except urllib.error.HTTPError as e:
                if tentativa == 3 or not (e.code == 429 or e.code >= 500):
                    raise
                time.sleep(5 * 2 ** tentativa)
        time.sleep(self.pausa)
        linhas = [l[5:].strip() for l in texto.splitlines() if l.startswith("data:")] or [texto]
        msg = json.loads(linhas[-1])
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg["result"]

    def ler(self, ferramenta: str, **args) -> dict:
        if ferramenta not in LEITURA:
            raise PermissionError(f"{ferramenta} não está na lista branca de leitura")
        res = self._post("tools/call", {"name": ferramenta, "arguments": args})
        if res.get("isError"):
            raise RuntimeError(res["content"][0].get("text", "erro"))
        if "structuredContent" in res:
            return res["structuredContent"]
        return json.loads(res["content"][0]["text"])

    def transacoes(self, de: date, ate: date, limite: int = 100) -> list[dict]:
        pagina, todas = 1, []
        while True:
            r = self.ler("listar_transacoes", de=de.isoformat(), ate=ate.isoformat(), pagina=pagina, limite=limite)
            itens = r.get("transacoes") or r.get("dados") or r.get("items") or []
            todas += itens
            if pagina >= int(r.get("totalDePaginas") or r.get("paginacao", {}).get("totalDePaginas") or 1):
                return todas
            pagina += 1


def para_transacao(t: dict) -> Transacao:
    return Transacao(date.fromisoformat(str(t["data"])[:10]), t.get("descricao") or "", float(t["valor"]),
                     bool(t.get("transferenciaInterna")))
