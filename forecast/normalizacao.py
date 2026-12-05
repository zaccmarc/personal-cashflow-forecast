from __future__ import annotations
import re
from .modelos import Transacao

_RUIDO = re.compile(r"\d+\s*/\s*\d+|\d+|[^a-zà-ú ]", re.IGNORECASE)


def chave_descricao(texto: str) -> str:
    """Normaliza a descrição para agrupar lançamentos parecidos (remove números e símbolos)."""
    return re.sub(r"\s+", " ", _RUIDO.sub(" ", texto.lower())).strip()


def consumo_e_renda(transacoes: list[Transacao]):
    """Separa renda e consumo, ignorando transferências internas."""
    validas = [t for t in transacoes if not t.interna]
    return [t for t in validas if t.valor > 0], [t for t in validas if t.valor < 0]
