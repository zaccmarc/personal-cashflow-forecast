"""Filtro aplicado à base ANTES de qualquer cálculo: conta, categoria, caixinha, tag."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class Filtro:
    contas: set[str] = field(default_factory=set)
    categorias: set[str] = field(default_factory=set)
    caixinhas: set[str] = field(default_factory=set)
    tags: set[str] = field(default_factory=set)

    def aceita(self, t: dict) -> bool:
        if self.contas and t["conta_id_externo"] not in self.contas:
            return False
        if self.categorias and t["categoria_id"] not in self.categorias:
            return False
        if self.caixinhas and t["caixinha_id"] not in self.caixinhas:
            return False
        if self.tags and not (self.tags & set(filter(None, str(t["tags"]).split("|")))):
            return False
        return True

    def aplicar(self, linhas: list[dict]) -> list[dict]:
        return [t for t in linhas if self.aceita(t)]
