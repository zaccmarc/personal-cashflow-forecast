from __future__ import annotations
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Transacao:
    """Formato normalizado, independente da fonte (AUVP, Open Finance, CSV)."""
    data: date
    descricao: str
    valor: float            # entrada positiva, saída negativa
    interna: bool = False   # transferência entre contas próprias


@dataclass(frozen=True)
class Recorrente:
    descricao: str
    valor_tipico: float     # com sinal
    dia_tipico: int         # dia do mês
    ocorrencias: int


@dataclass(frozen=True)
class Compromisso:
    data: date
    descricao: str
    valor: float            # com sinal
    origem: str             # "recorrente" | "parcela" | "fatura"
