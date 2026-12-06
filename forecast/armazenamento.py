"""Armazenamento: interface + SQLite em memória (cópia de trabalho da planilha).

A planilha é a fonte da verdade; aqui o esquema espelha as abas. Chave única: (fonte, id_externo).
Carga idempotente: repetir a extração não duplica, só atualiza visto_ultima_vez.
"""
from __future__ import annotations
import sqlite3
from typing import Protocol

COLUNAS_TRANSACAO = ["fonte", "id_externo", "conta_id_externo", "data", "descricao", "valor", "tipo", "interna",
                     "ignorada", "mes_referencia", "categoria_id", "caixinha_id", "tags",
                     "visto_primeira_vez", "visto_ultima_vez"]


class Armazenamento(Protocol):
    def upsert_transacoes(self, linhas: list[dict], visto_em: str) -> tuple[int, int]: ...
    def transacoes(self) -> list[dict]: ...


class SqliteMemoria:
    def __init__(self):
        self.c = sqlite3.connect(":memory:")
        self.c.row_factory = sqlite3.Row
        tipos = {"valor": "REAL", "interna": "INTEGER", "ignorada": "INTEGER"}
        cols = ", ".join(f"{k} {tipos.get(k, 'TEXT')}" for k in COLUNAS_TRANSACAO)
        self.c.execute(f"CREATE TABLE transacao ({cols}, PRIMARY KEY (fonte, id_externo))")

    def upsert_transacoes(self, linhas: list[dict], visto_em: str) -> tuple[int, int]:
        """Retorna (novas, atualizadas)."""
        novas = atualizadas = 0
        for l in linhas:
            ex = self.c.execute("SELECT 1 FROM transacao WHERE fonte=? AND id_externo=?",
                                (l["fonte"], l["id_externo"])).fetchone()
            if ex:
                campos = [k for k in COLUNAS_TRANSACAO if k not in ("fonte", "id_externo", "visto_primeira_vez", "visto_ultima_vez")]
                sets = ", ".join(f"{k}=?" for k in campos) + ", visto_ultima_vez=?"
                self.c.execute(f"UPDATE transacao SET {sets} WHERE fonte=? AND id_externo=?",
                               [l.get(k, "") for k in campos] + [visto_em, l["fonte"], l["id_externo"]])
                atualizadas += 1
            else:
                reg = {k: l.get(k, "") for k in COLUNAS_TRANSACAO}
                reg["visto_primeira_vez"] = reg["visto_ultima_vez"] = visto_em
                self.c.execute(f"INSERT INTO transacao VALUES ({','.join('?' * len(COLUNAS_TRANSACAO))})",
                               [reg[k] for k in COLUNAS_TRANSACAO])
                novas += 1
        return novas, atualizadas

    def transacoes(self) -> list[dict]:
        return [dict(r) for r in self.c.execute("SELECT * FROM transacao ORDER BY data, id_externo")]
