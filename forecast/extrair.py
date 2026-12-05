"""Extração AUVP -> linhas normalizadas da tabela `transacao` (carga idempotente)."""
from __future__ import annotations
from datetime import date, datetime, timezone


def _id(x) -> str:
    return "" if x is None else str(x.get("id") if isinstance(x, dict) else x)


def normalizar_transacao(t: dict) -> dict:
    """Um item bruto do AUVP -> uma linha do esquema. Só mapeia campos; sem regra de negócio."""
    tags = t.get("tags") or []
    return {
        "fonte": "auvp", "id_externo": str(t["id"]),
        "conta_id_externo": _id(t.get("conta")),
        "data": str(t["data"])[:10], "descricao": t.get("descricao") or "",
        "valor": float(t["valor"]), "tipo": t.get("tipo") or "",
        "interna": int(bool(t.get("transferenciaInterna"))), "ignorada": int(bool(t.get("ignorada"))),
        "mes_referencia": t.get("mesReferencia") or "",
        "categoria_id": _id(t.get("categoriaId")),
        "caixinha_id": "",  # o AUVP não traz a caixinha na transação: deriva-se da categoria (aba caixinha)
        "tags": "|".join(_id(x) for x in tags),
    }


def extrair_transacoes(cliente, armazenamento, de: date, ate: date, agora: datetime | None = None) -> dict:
    brutas = cliente.transacoes(de, ate)
    visto = (agora or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    novas, atualizadas = armazenamento.upsert_transacoes([normalizar_transacao(t) for t in brutas], visto)
    return {"lidas": len(brutas), "novas": novas, "atualizadas": atualizadas}
