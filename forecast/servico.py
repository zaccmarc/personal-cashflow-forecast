"""Serviço de cálculo: lê as abas da planilha (já exportadas) e responde às perguntas do forecast.

Entrada: dict aba -> lista de linhas (dicts), como sai de `pipeline.de_matriz`. Nada é gravado aqui;
simulações (cenários) só alteram o cálculo em memória.
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from pathlib import Path
from .cartao import fatura_aberta
from . import calendario as _cal
from .decisoes import ler_premissas, ler_decisoes, naturezas, ids_ignorados, eventos_decididos, recorrentes_manuais, recorrentes_ignorados, apelidos, aplicar_mapeamento, aplicar_fonte
from .filtro import Filtro
from .modelos import Transacao, Compromisso
from .normalizacao import chave_descricao
from .pipeline import ABAS, de_matriz, ultimos_saldos
from .pode_gastar import posso_gastar
from .projecao import projetar_saldo
from .recorrentes import detectar_recorrentes, proximas_ocorrencias
from .variavel import serie_variavel, regra_de_tres, media_longa, acumulado, e_parcela, PAGAMENTOS

ABAS_LEITURA = ["transacao", "conta", "saldo_snapshot", "caixinha", "categoria", "decisao", "premissa", "fatura", "previsao", "compra", "raw_extracao",
                "vr_transacao"]


def carregar_dir(pasta: str) -> dict[str, list[dict]]:
    """Lê <pasta>/<aba>.json: matriz pura ou a resposta do conector ({"values": [...]})."""
    dados = {}
    for aba in ABAS_LEITURA:
        arq = Path(pasta) / f"{aba}.json"
        if not arq.exists():
            dados[aba] = []
            continue
        m = json.loads(arq.read_text())
        m = m["values"] if isinstance(m, dict) else m
        dados[aba] = de_matriz(aba, m) if m else []
    return aplicar_mapeamento(aplicar_fonte(dados))


def montar_filtro(dados: dict, contas=(), categorias=(), caixinhas=(), tags=()) -> Filtro:
    """Aceita id ou nome em conta, categoria e caixinha."""
    def ids(valores, linhas, chave_nome="nome"):
        por_nome = {str(l[chave_nome]).strip().lower(): str(l["id_externo"]) for l in linhas}
        return {por_nome.get(str(v).strip().lower(), str(v)) for v in valores}
    return Filtro(ids(contas, dados["conta"]), ids(categorias, dados["categoria"]),
                  ids(caixinhas, dados["caixinha"]), {str(t) for t in tags})


def _tx(l: dict, interna: bool | None = None) -> Transacao:
    return Transacao(date.fromisoformat(str(l["data"])[:10]), l["descricao"], float(l["valor"]),
                     bool(int(l.get("interna") or 0)) if interna is None else interna)


def _gasto(l) -> bool:
    return l["descricao"].strip().lower() not in PAGAMENTOS


def _grupo(simbolo_dias: list, hoje: date, eventos: list[Compromisso], saldo: dict, fim: date) -> list[dict]:
    semanas, ini = [], hoje
    while ini < fim:
        f = min(ini + timedelta(days=7), fim)
        ev = [e for e in eventos if ini < e.data <= f]
        semanas.append({"ate": f.isoformat(), "saldo_fim": saldo[f],
                        "entradas": round(sum(e.valor for e in ev if e.valor > 0), 2),
                        "saidas_comprometidas": round(sum(e.valor for e in ev if e.valor < 0), 2)})
        ini = f
    return semanas


def calcular(dados: dict, hoje: date, filtro: Filtro | None = None, eventos_extra: list[Compromisso] | None = None,
             serie: bool = False) -> dict:
    prem = ler_premissas(dados["premissa"])
    dec = ler_decisoes(dados["decisao"])
    nat, origem_nat = naturezas(dados["caixinha"], dec)
    ign = ids_ignorados(dec)
    tipo = {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    todas = [t for t in dados["transacao"] if str(t["id_externo"]) not in ign]
    historico_ini = min((date.fromisoformat(str(t["data"])[:10]) for t in todas), default=hoje)
    fim = hoje + timedelta(days=int(prem["horizonte_dias"]))
    filtro = filtro or Filtro()
    recorte = bool(filtro.categorias or filtro.caixinhas or filtro.tags)
    base = Filtro(contas=filtro.contas).aplicar(todas)
    calc = filtro.aplicar(todas) if recorte else base
    avisos = []
    if (hoje - historico_ini).days < 150:
        avisos.append(f"Histórico de {(hoje - historico_ini).days} dias na planilha: recorrentes e média longa ficam fracas. "
                      "O ideal é pelo menos 6 meses.")
    eventos_dec, av = eventos_decididos(dec, hoje, fim)
    avisos += av
    extra = (eventos_dec if not recorte else []) + list(eventos_extra or [])

    cc = [_tx(l, False) for l in calc if tipo.get(l["conta_id_externo"]) == "BANK"]
    cartao = [_tx(l) for l in calc if tipo.get(l["conta_id_externo"]) == "CREDIT" and not int(l.get("ignorada") or 0)]
    lancados = [t for t in cc + cartao if t.descricao.strip().lower() not in PAGAMENTOS]  # inclui o futuro já lançado
    passado = [t for t in lancados if t.data <= hoje and not e_parcela(t.descricao)]       # parcela não é recorrente
    m = int(prem["recorrentes_meses"])
    declarados, ignorados = recorrentes_manuais(dec), recorrentes_ignorados(dec)
    def ja_lancado(e):   # a cobrança declarada que o banco já trouxe (mesma época do mês, valor até 30% diferente)
        d = next((d for d in declarados if d["descricao"] == e.descricao and d["valor"] == e.valor), None)
        return d and d["texto"] and any(d["texto"] in chave_descricao(t.descricao) and abs((t.data - e.data).days) <= 7
                                        and abs(t.valor - e.valor) <= 0.3 * abs(e.valor) for t in lancados)
    # venceu há até 3 dias e o extrato ainda não mostra: continua a sair, amanhã, em vez de sumir do saldo
    for e in eventos_decididos(dec, hoje - timedelta(days=4), hoje)[0] if not recorte else []:
        if e.valor < 0 and timedelta(0) <= hoje - e.data <= timedelta(days=3) and not ja_lancado(e) and not any(
                abs((t.data - e.data).days) <= 7 and abs(t.valor - e.valor) <= 0.03 * abs(e.valor) for t in lancados):
            extra.append(Compromisso(hoje + timedelta(days=1), e.descricao, e.valor, e.origem))
            avisos.append(f"'{next((v for k, v in apelidos(dec) if k in e.descricao.lower()), e.descricao)}' era para {e.data:%d/%m} e ainda não apareceu no extrato; segue contando como a pagar.")
    extra = [e for e in extra if not ja_lancado(e)]
    def detectados(ts, sinal):   # o que o usuário declarou ou mandou ignorar não entra outra vez pelo detector
        return [r for r in detectar_recorrentes(ts, sinal=sinal, ultimos_meses=m) if not any(k in r.descricao for k in ignorados)
                and not any(d["texto"] and d["texto"] in r.descricao and abs(d["valor"] - r.valor_tipico) <= 0.15 * abs(d["valor"]) for d in declarados)]
    rec_saidas = detectados(passado, -1)
    saidas_rec = proximas_ocorrencias(rec_saidas, lancados, hoje, fim)
    chaves_rec = {r.descricao for r in rec_saidas}

    # variável: sempre sobre o que o filtro deixou passar
    manuais = [(r["texto"], r["valor"]) for r in declarados if r["texto"]]
    calc_var = [l for l in calc if not any(k in chave_descricao(l["descricao"]) and abs(float(l["valor"]) - v) <= 0.5
                                           for k, v in manuais)]   # já contado como recorrente declarado
    sv = serie_variavel(calc_var, nat, bool(prem["sem_caixinha_e_variavel"]), chaves_rec, hoje, chave_descricao)
    horizonte = (fim - hoje).days
    r3 = regra_de_tres(sv, hoje, int(prem["janela_regra_de_tres_dias"]), historico_ini)
    ml = media_longa(sv, hoje, int(prem["janela_media_longa_dias"]), int(prem["janela_regra_de_tres_dias"]), historico_ini)
    dias = [hoje + timedelta(days=i) for i in range(1, horizonte + 1)]
    var = {"regra_de_tres": {k: v for k, v in r3.items()},
           "media_longa": dict(ml) if ml else {"indisponivel": "o histórico ainda não passa da janela da média curta"}}
    for nome in var:
        e = var[nome].get("estimado_dia")
        if e is not None:
            var[nome]["por_semana"], var[nome]["por_mes"] = round(7 * e, 2), round(30 * e, 2)

    saida = {"hoje": hoje.isoformat(), "fim": fim.isoformat(), "recorte_de_gasto": recorte,
             "filtro": {k: sorted(v) for k, v in vars(filtro).items() if v}, "gasto_variavel": var, "avisos": avisos,
             "definicoes_usadas": {
                 "natureza_das_caixinhas": {c["nome"]: f"{nat[str(c['id_externo'])]} ({origem_nat[str(c['id_externo'])]})"
                                            for c in dados["caixinha"]},
                 "reserva_minima": prem["reserva_minima_brl"], "horizonte_dias": horizonte,
                 "janelas": {"regra_de_tres_dias": prem["janela_regra_de_tres_dias"],
                             "media_longa_dias": prem["janela_media_longa_dias"]},
                 "cartao": {"fechamento": prem["cartao_dia_fechamento"], "pagamento": prem["cartao_dia_pagamento"]},
                 "sem_caixinha_conta_como_variavel": prem["sem_caixinha_e_variavel"]}}

    if recorte:
        futuros = [Compromisso(t.data, t.descricao, t.valor, "parcela") for t in cc + cartao if hoje < t.data <= fim and t.valor < 0]
        saida["comprometido_no_recorte"] = [_ev(e) for e in sorted(saidas_rec + futuros, key=lambda e: e.data)]
        saida["avisos"].append("Recorte de gasto: mostra só o gasto estimado e comprometido do recorte. "
                               "O teto de gasto vale para o caixa inteiro (rode sem filtro de caixinha, categoria ou tag).")
        return saida

    entradas = proximas_ocorrencias(detectados([t for t in cc if t.data <= hoje], +1),
                                    cc, hoje, fim)
    # recorrente cobrado no cartão sai do caixa na fatura do ciclo, não no dia da cobrança
    ult_no_cartao = {}
    for no_cartao, ts in ((False, cc), (True, cartao)):
        for t in ts:
            k = chave_descricao(t.descricao)
            if t.data <= hoje and t.valor < 0 and (k not in ult_no_cartao or t.data >= ult_no_cartao[k][0]):
                ult_no_cartao[k] = (t.data, no_cartao)
    no_cartao = [c for c in saidas_rec if ult_no_cartao.get(c.descricao, (None, False))[1]]
    saidas_rec = [c for c in saidas_rec if c not in no_cartao]
    no_cartao += [Compromisso(e.data, e.descricao, e.valor, "decisao") for e in extra if e.origem == "decisao_cartao"]
    extra = [e for e in extra if e.origem != "decisao_cartao"]
    cartao = cartao + [Transacao(c.data, f"{c.descricao} (previsto)", c.valor) for c in no_cartao]
    saida["cartao_previsto"] = [_ev(c) for c in no_cartao]   # pela data da cobrança; já somado em `faturas`
    faturas, d = [], hoje
    while d < fim:
        f = fatura_aberta(cartao, d, int(prem["cartao_dia_fechamento"]), int(prem["cartao_dia_pagamento"]))
        if f and hoje < f.data <= fim and all(f.data != x.data for x in faturas):
            faturas.append(f)
        d += timedelta(days=28)
    ultimo = ultimos_saldos(dados["saldo_snapshot"])
    saldo0 = sum(float(s["saldo"]) for c, s in ultimo.items()
                 if tipo.get(c) == "BANK" and (not filtro.contas or c in filtro.contas))
    comprom = saidas_rec + faturas + [e for e in extra if e.valor < 0]
    receb = entradas + [e for e in extra if e.valor > 0]
    proj = projetar_saldo(saldo0, hoje, fim, comprom, receb)
    reserva = float(prem["reserva_minima_brl"])
    saida["saldo_caixa"] = round(saldo0, 2)
    saida["contas_detectadas"] = [{"descricao": r.descricao, "valor": r.valor_tipico, "dia": r.dia_tipico} for r in rec_saidas]
    saida["teto_sem_gasto_variavel"] = posso_gastar(proj.saldo_por_dia, hoje, reserva)
    saida["menor_saldo"] = {"valor": proj.menor_saldo, "dia": proj.dia_menor_saldo.isoformat()}
    saida["saldo_final"] = proj.saldo_por_dia[fim]
    series = {"sem_variavel": proj.saldo_por_dia}
    sobra = {}
    for nome, pd in (("regra_de_tres", {x: r3["estimado_dia"] for x in dias}), ("media_longa", {x: ml["estimado_dia"] for x in dias} if ml else None)):
        if pd is None:
            continue
        acc = acumulado(pd)
        sv_saldo = {x: round(proj.saldo_por_dia[x] - acc[x], 2) for x in dias}
        series[nome] = sv_saldo
        sobra[nome] = {**posso_gastar(sv_saldo, hoje, reserva), "saldo_final": sv_saldo[fim],
                       "menor_saldo": min(sv_saldo.values())}
    saida["posso_gastar_alem_do_habitual"] = sobra
    # comportamento: o que acontece com o saldo em cada ritmo de gasto variável
    teto_dia = saida["teto_sem_gasto_variavel"]["por_dia"]
    series["teto"] = {x: round(proj.saldo_por_dia[x] - teto_dia * (i + 1), 2) for i, x in enumerate(dias)}
    medias = {"teto": teto_dia, "regra_de_tres": r3["estimado_dia"],
              "media_longa": ml["estimado_dia"] if ml else None}
    comportamento = []
    for nome in ("teto", "regra_de_tres", "media_longa"):
        if medias[nome] is None:
            continue
        sr = series[nome]
        dmin = min(sr, key=sr.get)
        neg = next((x for x in dias if sr[x] < reserva), None)
        ult = next((x for x in reversed(dias) if sr[x] < reserva), None)
        comportamento.append({"cenario": nome, "por_dia": round(medias[nome], 2), "por_semana": round(7 * medias[nome], 2),
                              "por_mes": round(30 * medias[nome], 2), "saldo_final": sr[fim], "menor_saldo": sr[dmin],
                              "dia_menor_saldo": dmin.isoformat(), "primeiro_dia_abaixo_da_reserva": neg.isoformat() if neg else None,
                              "ultimo_dia_abaixo_da_reserva": ult.isoformat() if ult else None})
    saida["comportamento"] = comportamento
    # o que já passou (ex.: quitação com data vencida) está no saldo de hoje: não entra na lista nem nos totais
    todos = sorted((e for e in comprom + receb if hoje < e.data <= fim), key=lambda e: e.data)
    saida["eventos"] = [_ev(e) for e in todos]
    saida["semanas"] = _grupo(dias, hoje, todos, proj.saldo_por_dia, fim)
    if serie:
        saida["serie"] = {k: {x.isoformat(): v for x, v in s.items()} for k, s in series.items()}
        vd = {"teto": {x: teto_dia for x in dias}, "regra_de_tres": {x: r3["estimado_dia"] for x in dias}}
        if ml:
            vd["media_longa"] = {x: ml["estimado_dia"] for x in dias}
        saida["calendario"] = _cal.montar(hoje, fim, todos, series, vd, cartao, int(prem["cartao_dia_fechamento"]))
    for s in sobra.values():
        s["dia_critico"] = s["dia_critico"].isoformat() if s["dia_critico"] else None
    saida["teto_sem_gasto_variavel"]["dia_critico"] = saida["teto_sem_gasto_variavel"]["dia_critico"].isoformat() \
        if saida["teto_sem_gasto_variavel"]["dia_critico"] else None
    return saida


def _ev(e: Compromisso) -> dict:
    return {"data": e.data.isoformat(), "descricao": e.descricao, "valor": e.valor, "origem": e.origem}
