"""Gasto variável: duas estimativas simples e comparáveis.

Variável = saída de caixinha de natureza `variavel` que não é recorrente, parcela, transferência
interna nem pagamento de fatura. As duas estimativas são médias diárias,
uma curta (`regra_de_tres`, 90 dias) e uma longa (`media_longa`, 180 dias). A regressão linear (tendência dos totais semanais)
ficou só no teste retroativo (`backtest.py`), porque errou mais do que repetir o mês anterior.
"""
from __future__ import annotations
import re
from datetime import date, timedelta

PAGAMENTOS = {"pagamento de fatura", "pagamento recebido"}
_PARCELA = re.compile(r"\b\d{1,2}\s*/\s*\d{1,2}\s*$")


def e_parcela(descricao: str) -> bool:
    return bool(_PARCELA.search(descricao))


def serie_variavel(linhas: list[dict], naturezas: dict, sem_caixinha_variavel: bool, chaves_recorrentes: set,
                   hoje: date, chave) -> list[tuple[date, float]]:
    out = []
    for l in linhas:
        v, d = float(l["valor"]), date.fromisoformat(str(l["data"])[:10])
        if v >= 0 or d > hoje or int(l.get("interna") or 0) or int(l.get("ignorada") or 0):
            continue
        desc = l["descricao"]
        if desc.strip().lower() in PAGAMENTOS or e_parcela(desc) or chave(desc) in chaves_recorrentes:
            continue
        cid = str(l.get("caixinha_id") or "")
        nat = naturezas.get(cid) if cid else ("variavel" if sem_caixinha_variavel else None)
        if nat == "variavel":
            out.append((d, -v))
    return out


def regra_de_tres(serie, hoje: date, janela: int, inicio_historico: date) -> dict:
    inicio = max(hoje - timedelta(days=janela - 1), inicio_historico)
    dias = (hoje - inicio).days + 1
    total = sum(v for d, v in serie if inicio <= d <= hoje)
    return {"estimado_dia": round(total / dias, 2), "base_dias": dias, "total_na_base": round(total, 2)}


def media_longa(serie, hoje: date, janela: int, janela_curta: int, inicio_historico: date) -> dict | None:
    """Mesma conta da regra de três numa janela maior. None quando o histórico não passa da janela curta (daria o mesmo número)."""
    if (hoje - inicio_historico).days + 1 <= janela_curta:
        return None
    return regra_de_tres(serie, hoje, janela, inicio_historico)


def _ols(ys: list[float]) -> tuple[float, float]:
    n = len(ys)
    mx, my = (n - 1) / 2, sum(ys) / n
    sxx = sum((i - mx) ** 2 for i in range(n))
    b = sum((i - mx) * (y - my) for i, y in enumerate(ys)) / sxx
    return my - b * mx, b


def regressao(serie, hoje: date, semanas: int, inicio_historico: date, horizonte: int) -> dict | None:
    """Semanas fechadas de 7 dias terminando em `hoje`; precisa de pelo menos 4. None se não houver base."""
    blocos = []
    for k in range(semanas, 0, -1):
        fim, ini = hoje - timedelta(days=7 * (k - 1)), hoje - timedelta(days=7 * k - 1)
        if ini >= inicio_historico:
            blocos.append(round(sum(v for d, v in serie if ini <= d <= fim), 2))
    if len(blocos) < 4:
        return None
    a, b = _ols(blocos)
    n = len(blocos)
    previstas = [max(a + b * (n + j), 0.0) for j in range((horizonte + 6) // 7 + 1)]
    por_dia = {hoje + timedelta(days=i): previstas[(i - 1) // 7] / 7 for i in range(1, horizonte + 1)}
    return {"semanas_na_base": n, "total_por_semana_base": blocos, "tendencia_por_semana": round(b, 2),
            "proxima_semana": round(previstas[0], 2), "estimado_dia": round(previstas[0] / 7, 2),
            "por_dia": por_dia}


def acumulado(por_dia: dict[date, float]) -> dict[date, float]:
    acc, out = 0.0, {}
    for d in sorted(por_dia):
        acc += por_dia[d]
        out[d] = acc
    return out
