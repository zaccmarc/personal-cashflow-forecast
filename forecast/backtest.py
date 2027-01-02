"""Teste retroativo do gasto variável: quanto cada método teria errado em meses que ele não viu.

Para cada mês já fechado, volta para a véspera do dia 1, esconde tudo o que veio depois, prevê o gasto variável do mês
com as mesmas funções do forecast e compara com o que aconteceu. Não grava nada.

WAPE = soma dos erros (sem sinal) / soma do gasto real. 20% = errou, no total, um quinto do que foi gasto.
Viés = soma dos erros com sinal / soma do gasto real. Positivo: previu mais do que gastou.
`mes_anterior` é o chute simples (repete o último mês fechado): método que não ganha dele não se justifica.
`regressao` (tendência linear) não é usada no forecast; fica aqui para saber se um dia, com mais histórico, passa a valer a pena.
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from pathlib import Path
from .decisoes import aplicar_fonte, aplicar_mapeamento, ler_decisoes, ler_premissas, naturezas, ids_ignorados, recorrentes_manuais
from .normalizacao import chave_descricao
from .pipeline import de_matriz, ABAS
from .servico import calcular
from .variavel import media_longa, regra_de_tres, regressao, serie_variavel

METODOS = ("regra_de_tres", "media_longa", "mes_anterior", "regressao")
SEMANAS_REGRESSAO = 12
MINIMO_MESES = 6   # com menos que isso o resultado é só um indício


def _mais(d: date, n: int) -> date:
    a, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(a, m + 1, 1)


def com_historico(dados: dict, pasta: str) -> dict:
    """Soma às linhas da planilha as transações de uma extração mais longa (<pasta>/novas.json). A linha da planilha vence."""
    novas = json.loads(Path(pasta, "novas.json").read_text())
    out = dict(dados)
    for aba in ("transacao", "caixinha", "categoria", "conta"):
        ja = {str(l["id_externo"]) for l in dados.get(aba, [])}
        out[aba] = dados.get(aba, []) + [l for l in de_matriz(aba, [ABAS[aba]] + novas.get(aba, [])) if str(l["id_externo"]) not in ja]
    return aplicar_mapeamento(aplicar_fonte(out))


def serie_da_origem(dados: dict, origem: date, ate: date) -> list[tuple[date, float]]:
    """Gasto variável dia a dia até `ate`, separado do gasto fixo só com o que se sabia em `origem`."""
    dec, prem = ler_decisoes(dados["decisao"]), ler_premissas(dados["premissa"])
    ign = ids_ignorados(dec)
    todas = [t for t in dados["transacao"] if str(t["id_externo"]) not in ign]
    sabia = {**dados, "transacao": [t for t in todas if str(t["data"])[:10] <= origem.isoformat()]}
    fixos = {c["descricao"] for c in calcular(sabia, origem)["contas_detectadas"]}
    manuais = [(r["texto"], r["valor"]) for r in recorrentes_manuais(dec) if r["texto"]]
    linhas = [l for l in todas if not any(k in chave_descricao(l["descricao"]) and abs(float(l["valor"]) - v) <= 0.5 for k, v in manuais)]
    return serie_variavel(linhas, naturezas(dados["caixinha"], dec)[0], bool(prem["sem_caixinha_e_variavel"]), fixos, ate, chave_descricao)


def prever(serie: list[tuple[date, float]], origem: date, ini: date, fim: date, prem: dict, historico_ini: date) -> dict[str, float | None]:
    """Total previsto de `ini` a `fim` por método, usando só o que a série tem até `origem`."""
    vista = [(d, v) for d, v in serie if d <= origem]
    r3 = regra_de_tres(vista, origem, int(prem["janela_regra_de_tres_dias"]), historico_ini)["estimado_dia"]
    ml = media_longa(vista, origem, int(prem["janela_media_longa_dias"]), int(prem["janela_regra_de_tres_dias"]), historico_ini)
    rg = regressao(vista, origem, SEMANAS_REGRESSAO, historico_ini, (fim - origem).days)
    ult = _mais(origem + timedelta(days=1), -1)
    return {"regra_de_tres": round(r3 * ((fim - ini).days + 1), 2),
            "media_longa": round(ml["estimado_dia"] * ((fim - ini).days + 1), 2) if ml else None,
            "regressao": round(sum(v for d, v in rg["por_dia"].items() if ini <= d <= fim), 2) if rg else None,
            "mes_anterior": round(sum(v for d, v in vista if d >= ult), 2)}


def _resumo(linhas: list[dict]) -> dict:
    real = sum(l["real"] for l in linhas)
    if not linhas or real <= 0:
        return {}
    return {m: {"wape": round(100 * sum(abs(l["previsto"][m] - l["real"]) for l in linhas) / real, 1),
                "vies": round(100 * sum(l["previsto"][m] - l["real"] for l in linhas) / real, 1),
                "acertou_mais_em": sum(min(l["previsto"], key=lambda k: abs(l["previsto"][k] - l["real"])) == m for l in linhas)}
            for m in METODOS}


def testar(dados: dict, hoje: date) -> dict:
    """WAPE por método, para o primeiro e o segundo mês à frente, nos mesmos meses para todos."""
    prem = ler_premissas(dados["premissa"])
    historico = min((date.fromisoformat(str(t["data"])[:10]) for t in dados["transacao"]), default=hoje)
    base = historico if historico.day == 1 else _mais(historico, 1)   # o primeiro mês pela metade não serve de "mês anterior"
    janela = max(int(prem["janela_regra_de_tres_dias"]), 7 * SEMANAS_REGRESSAO)
    saida = {"1_mes_a_frente": [], "2_meses_a_frente": []}
    alvo = _mais(base, 1)
    while _mais(alvo, 1) <= hoje + timedelta(days=1):   # só mês fechado
        origem = alvo - timedelta(days=1)
        if (origem - historico).days + 1 >= janela:
            fins = [(k, _mais(alvo, i), _mais(alvo, i + 1) - timedelta(days=1)) for i, k in enumerate(saida)]
            serie = serie_da_origem(dados, origem, min(hoje, fins[-1][2]))
            for k, ini, fim in fins:
                p = prever(serie, origem, ini, fim, prem, historico) if fim <= hoje else {}
                if p and None not in p.values():
                    saida[k].append({"mes": ini.isoformat()[:7], "real": round(sum(v for d, v in serie if ini <= d <= fim), 2), "previsto": p})
        alvo = _mais(alvo, 1)
    n, avisos = len(saida["1_mes_a_frente"]), []
    if n < MINIMO_MESES:
        avisos.append(f"Só {n} mês(es) testado(s): é pouco para escolher um método. Traga mais histórico (`extrair --meses 24`) para uma pasta "
                      "local e rode de novo.")
    return {"historico_desde": historico.isoformat(), "meses_testados": n,
            "resumo": {k: _resumo(l) for k, l in saida.items()}, "por_mes": saida, "avisos": avisos,
            "nota": "wape e vies em % do gasto variável real; vies > 0 = previu mais do que gastou. As definições de hoje (caixinhas, contas "
                    "declaradas) valem para o passado inteiro; as contas recorrentes são detectadas só com o que se sabia na época.",
            "nada_foi_gravado": True}
