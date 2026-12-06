"""Previsões guardadas (aba `previsao`) e medição de erro contra o realizado."""
from __future__ import annotations
import json
from datetime import date, datetime, timezone
from statistics import mean
from .pipeline import ultimos_saldos

CAB = ["gerada_em", "metodo", "data_alvo", "horizonte_dias", "filtro_json", "saldo_projetado", "posso_gastar_dia",
       "premissas_json", "realizado"]


def linhas_previsao(res: dict, agora: datetime | None = None) -> list[list]:
    """Uma linha por método e por fim de semana do horizonte. Só conteúdo novo: a aba é só de acréscimo."""
    ts = (agora or datetime.now(timezone.utc)).isoformat(timespec="seconds")
    hoje = date.fromisoformat(res["hoje"])
    filtro, prem = json.dumps(res["filtro"], ensure_ascii=False, sort_keys=True), json.dumps(res["definicoes_usadas"]["janelas"])
    pg = {"sem_variavel": res["teto_sem_gasto_variavel"], **res["posso_gastar_alem_do_habitual"]}
    out = []
    for metodo, serie in res["serie"].items():
        if metodo == "teto":   # hipótese de gasto, não uma previsão de saldo
            continue
        for ate in [s["ate"] for s in res["semanas"]]:
            out.append([ts, metodo, "'" + ate, (date.fromisoformat(ate) - hoje).days, filtro, serie[ate],
                        pg[metodo]["por_dia"], prem, ""])
    return out


def saldo_em(dados: dict, dia: date, hoje: date) -> float | None:
    """Saldo de caixa em `dia`, reconstruído do saldo atual desfazendo o movimento das contas correntes."""
    tipo = {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    atual = sum(float(s["saldo"]) for c, s in ultimos_saldos(dados["saldo_snapshot"]).items() if tipo.get(c) == "BANK")
    mov = sum(float(t["valor"]) for t in dados["transacao"] if tipo.get(t["conta_id_externo"]) == "BANK"
              and dia < date.fromisoformat(str(t["data"])[:10]) <= hoje)
    return round(atual - mov, 2)


def avaliar(dados: dict, hoje: date) -> dict:
    """Compara previsões cujo dia-alvo já passou com o saldo realizado. Erro = previsto - realizado."""
    linhas, atualizar = dados.get("previsao", []), []
    por_metodo: dict[str, list[tuple[int, float]]] = {}
    for i, l in enumerate(linhas, start=2):
        alvo = date.fromisoformat(str(l["data_alvo"])[:10])
        if alvo > hoje:
            continue
        real = saldo_em(dados, alvo, hoje)
        if str(l.get("realizado", "")).strip() == "":
            atualizar.append({"linha": i, "realizado": real})
        err = float(l["saldo_projetado"]) - real
        por_metodo.setdefault(l["metodo"], []).append((int(l["horizonte_dias"]), err))
    resumo = {m: {"n": len(v), "erro_absoluto_medio": round(mean(abs(e) for _, e in v), 2),
                  "vies": round(mean(e for _, e in v), 2)} for m, v in por_metodo.items()}
    return {"avaliadas": sum(r["n"] for r in resumo.values()), "por_metodo": resumo, "atualizar_coluna_realizado": atualizar,
            "nota": "vies > 0 = o método projetou saldo acima do realizado" if resumo else
                    "ainda não há previsão com dia-alvo no passado; volte depois da primeira semana"}
