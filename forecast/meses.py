"""Visão mês a mês: cada mês fechado do dia 1 ao último, o que entrou, o que foi gasto, o que foi para metas e com quanto terminou.

Até hoje vale o que passou nas contas correntes; depois, o plano: compromissos do motor, lista de compras (aba `compra`) e as
decisões `plano_gasto` e `plano_meta`. A fatura conta no mês em que é paga. Só lê; o painel apenas mostra o que sai daqui.
"""
from __future__ import annotations
import calendar, re, unicodedata
from collections import defaultdict
from datetime import date, timedelta
from math import floor
from .compras import compras_a_sair, ler_compras, primeiro_mes
from .decisoes import apelidos, ids_ignorados, ler_decisoes, ler_premissas, naturezas
from .normalizacao import chave_descricao
from .acompanhamento import outras_coisas
from .servico import calcular
from .variavel import PAGAMENTOS

DIAS = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")
LIVRES = (0, 250, 500, 750)   # opções do botão "outras coisas, por mês" (R$)
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
FOLGA = 300
N_DE_M = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*$")
UM = timedelta(days=1)


def _mais(ano: int, mes: int, n: int) -> tuple[int, int]:
    z = ano * 12 + mes - 1 + n
    return z // 12, z % 12 + 1


def _fim_mes(ano: int, mes: int) -> date:
    return date(ano, mes, calendar.monthrange(ano, mes)[1])


def _limite(v, fim: bool = False) -> date | None:
    """AAAA-MM ou AAAA-MM-DD; mês sem dia vale do primeiro (ou até o último) dia."""
    s = str(v or "")
    if not s:
        return None
    return date.fromisoformat(s) if len(s) > 7 else _fim_mes(int(s[:4]), int(s[5:7])) if fim else date.fromisoformat(s + "-01")


def ocorrencias(v: dict, de: date, ate: date) -> list[date]:
    """Dias em que uma regra cai, de `de` a `ate`: `data` (uma vez), `dia` (todo mês; 31 = último dia), `dia_semana` (toda semana) ou
    `dia_semana` com `semana` 1 a 4 ou "ultima" (uma vez por mês). `inicio` e `fim` são opcionais. ValueError se a regra não disser quando."""
    de, ate = max(de, _limite(v.get("inicio")) or de), min(ate, _limite(v.get("fim"), True) or ate)
    if v.get("data"):
        d = date.fromisoformat(str(v["data"]))
        return [d] if de <= d <= ate else []
    if v.get("dia_semana"):
        nome = unicodedata.normalize("NFKD", str(v["dia_semana"]).lower()).encode("ascii", "ignore").decode()[:3]
        d = de + timedelta(days=(DIAS.index(nome) - de.weekday()) % 7)
        todos = [d + timedelta(days=7 * i) for i in range((ate - d).days // 7 + 1)] if d <= ate else []
        s = str(v.get("semana") or "").lower()
        if not s:
            return todos
        if s.startswith(("ultima", "última")):
            return [x for x in todos if (x + timedelta(days=7)).month != x.month]
        return [x for x in todos if (x.day - 1) // 7 + 1 == int(s)]
    if not v.get("dia"):
        raise ValueError("diga quando: data, dia ou dia_semana")
    out, a, m = [], de.year, de.month
    while (a, m) <= (ate.year, ate.month):
        d = date(a, m, min(int(v["dia"]), calendar.monthrange(a, m)[1]))
        if de <= d <= ate:
            out.append(d)
        a, m = _mais(a, m, 1)
    return out


def dia_da_fatura(d: date, fechamento: int, pagamento: int) -> date:
    """Quando uma compra no cartão sai do caixa: compra no dia do fechamento já é da fatura seguinte (mesma regra do motor)."""
    fechamento, pagamento = min(fechamento, 28), min(pagamento, 28)
    a, m = _mais(d.year, d.month, 1 if d.day >= fechamento else 0)
    if pagamento < fechamento:
        a, m = _mais(a, m, 1)
    return date(a, m, pagamento)


def _realizado(dados: dict, de: date, hoje: date, dec: list[dict], nome) -> list[dict]:
    """O que passou nas contas correntes, já com grupo (entra, gasto, meta) e rótulo. Transferência entre contas próprias se anula e fica fora."""
    tipo = {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    cx = {str(c["id_externo"]): c["nome"] for c in dados["caixinha"]}
    nat, _ = naturezas(dados["caixinha"], dec)
    extra = {str(d["alvo"]): d["valor"] for d in dec if d.get("tipo") == "entrada_extra"}
    ign, out = ids_ignorados(dec), []
    for t in dados["transacao"]:
        dia, desc, v = str(t["data"])[:10], str(t["descricao"]), float(t["valor"])
        if tipo.get(t["conta_id_externo"]) != "BANK" or not de.isoformat() <= dia <= hoje.isoformat() or str(t["id_externo"]) in ign:
            continue
        x, c, low = extra.get(str(t["id_externo"]), {}), str(t.get("caixinha_id") or ""), desc.strip().lower()
        if low in PAGAMENTOS:
            g, n, p = "gasto", "Fatura do cartão", None
        elif int(t.get("interna") or 0) or low.startswith("transferência entre contas próprias"):
            g, n, p = "propria", "", None
        elif v > 0 and (x.get("reembolso") or "estorno" in low):
            g, n, p = "gasto", "Reembolsos e estornos", x.get("nome") or nome(desc)
        elif v > 0:
            g, n, p = "entra", x.get("nome") or nome(desc), None
        elif nat.get(c) in ("quitacao", "poupanca"):
            g, n, p = "meta", cx[c], nome(desc)
        else:
            g, n, p = "gasto", cx.get(c, "Sem caixinha"), nome(desc)
        out.append({"data": dia, "grupo": g, "nome": n, "valor": v, "parte": p, "extra": bool(x) and g == "entra"})
    return out


def _parcelas_a_vir(cartao: list[dict], dec: list[dict]) -> list[tuple[date, str, float]]:
    """Parcelas que a fonte ainda não lançou: continua cada "n/total" do último lançamento até o fim. Quem o usuário já declarou
    (`evento_futuro`, comando `onboarding --parcelas`) fica fora."""
    declaradas = {chave_descricao(str(d["valor"].get("descricao", d["alvo"]))) for d in dec if d.get("tipo") == "evento_futuro"}
    series: list[dict] = []
    for t in sorted(cartao, key=lambda t: str(t["data"])):
        desc, v = str(t["descricao"]).strip(), float(t["valor"])
        p = N_DE_M.search(desc)
        if not p or v >= 0 or chave_descricao(desc) in declaradas:
            continue
        nome, n, total = desc[:p.start()].strip(), int(p[1]), int(p[2])
        s = next((s for s in series if (s["nome"], s["total"]) == (nome, total) and abs(s["v"] - v) <= 1), None)   # centavos variam
        if s is None:
            series.append(s := {"nome": nome, "total": total, "v": v, "n": 0, "ult": []})
        if n > s["n"]:
            s["n"], s["ult"] = n, []
        if n == s["n"]:   # duas compras iguais no mesmo dia são duas séries
            s["ult"].append((date.fromisoformat(str(t["data"])[:10]), v))
    out = []
    for s in series:
        for d, v in s["ult"]:
            for i in range(1, s["total"] - s["n"] + 1):
                a, m = _mais(d.year, d.month, i)
                out.append((date(a, m, min(d.day, calendar.monthrange(a, m)[1])), f"{s['nome']} {s['n'] + i}/{s['total']}", v))
    return out


def _planejado(dados: dict, hoje: date, fim: date, prem: dict, dec: list[dict], nome, avisos: list[str],
               feitos: set = frozenset(), a_sair: set = frozenset()) -> list[dict]:
    """Tudo que o plano espera depois de hoje, até `fim`, menos a meta por regra (que depende do resultado do mês). `feitos`: gastos planejados
    deste mês que o extrato já trouxe, mesmo antes do dia. `a_sair`: os que venceram há pouco e o extrato não mostra; saem amanhã."""
    longo = {**dados, "premissa": [*dados["premissa"], {"chave": "horizonte_dias", "valor": str((fim - hoje).days)}]}
    r = calcular(longo, hoje)
    fech, pag = int(prem["cartao_dia_fechamento"]), int(prem["cartao_dia_pagamento"])
    itens, fatura = [], defaultdict(list)
    por = lambda d, g, n, v, **k: itens.append({"data": d if isinstance(d, str) else d.isoformat(), "grupo": g, "nome": n,
                                                "valor": round(v, 2), "parte": None, "extra": False, **k})

    def sai(d: date, forma: str, n: str, v: float):
        if forma == "cartao":
            p = dia_da_fatura(d, fech, pag)
            if hoje < p <= fim:
                fatura[p.isoformat()].append([n, round(v, 2)])
        else:
            por(d, "gasto", n, v)

    metas = {str(d["valor"].get("descricao", d["alvo"])) for d in dec if d.get("tipo") == "evento_futuro" and d["valor"].get("meta")}
    unicos = {str(d["valor"].get("descricao", d["alvo"])) for d in dec if d.get("tipo") == "evento_futuro"}
    for e in r["eventos"]:
        if e["origem"] == "fatura":
            continue   # refeita abaixo, com as partes
        n, meta = nome(e["descricao"]), e["descricao"] in metas or e["descricao"].startswith("quitação ")
        por(e["data"], "entra" if e["valor"] > 0 else "meta" if meta else "gasto", n, e["valor"], extra=e["valor"] > 0 and e["descricao"] in unicos)
    ign, tipo = ids_ignorados(dec), {c["id_externo"]: c["tipo"] for c in dados["conta"]}
    cartao = [t for t in dados["transacao"] if tipo.get(t["conta_id_externo"]) == "CREDIT" and str(t["id_externo"]) not in ign
              and not int(t.get("ignorada") or 0)]
    lancado = defaultdict(float)
    for t in cartao:
        if not int(t.get("interna") or 0):
            lancado[dia_da_fatura(date.fromisoformat(str(t["data"])[:10]), fech, pag)] += float(t["valor"])
    aberta = dia_da_fatura(hoje, fech, pag)   # fatura já fechada sai como no motor: só a do ciclo de hoje em diante
    for p, v in lancado.items():
        if aberta <= p <= fim and p > hoje:
            fatura[p.isoformat()].append(["Compras e parcelas já lançadas", round(v, 2)])
    for e in r["cartao_previsto"]:
        sai(date.fromisoformat(e["data"]), "cartao", nome(e["descricao"]), e["valor"])
    for d, n, v in _parcelas_a_vir(cartao, dec):
        if d > hoje:
            sai(d, "cartao", nome(n), v)

    no_caminho = compras_a_sair(dados, hoje)
    for c in ler_compras(dados.get("compra", [])):
        dia = c["comprada_em"] if c["status"] == "comprada" else c["data"]
        # comprada só conta enquanto o extrato não traz a compra (até 3 dias); depois ela já está nas transações
        if not dia or not c["valor"] or (c["status"] == "comprada" and c["id"] not in no_caminho):
            continue
        d = max(date.fromisoformat(dia), hoje + UM)   # atrasada: conta a partir de amanhã
        for i in range(c["parcelas"]):
            a, m = _mais(d.year, d.month, i)
            quando = date(a, m, min(d.day, calendar.monthrange(a, m)[1]))
            sai(quando, "debito" if c["forma"] == "debito" else "cartao", c["nome"] + (f" {i + 1}/{c['parcelas']}" if c["parcelas"] > 1 else ""),
                -c["valor"] / c["parcelas"])

    for d in dec:
        v = d["valor"]
        if d.get("tipo") != "plano_gasto" and not (d.get("tipo") == "plano_meta" and not v.get("regra")):
            continue
        try:
            atrasados = [hoje + UM for x in ocorrencias(v, hoje - 3 * UM, hoje) if d["tipo"] == "plano_gasto" and (str(d["alvo"]), x.isoformat()) in a_sair]
            for dia in atrasados + [x for x in ocorrencias(v, hoje + UM, fim) if (str(d["alvo"]), x.isoformat()) not in feitos]:
                if d["tipo"] == "plano_meta":
                    por(dia, "meta", str(d["alvo"]), -abs(float(v["valor"])))
                elif v.get("teto"):
                    por(dia, "gasto", str(d["alvo"]), -abs(float(v["valor"])), teto=True)
                else:
                    sai(dia, str(v.get("forma") or "debito"), str(d["alvo"]), -abs(float(v["valor"])))
        except (KeyError, ValueError) as e:
            avisos.append(f"A regra '{d['alvo']}' do plano ficou fora: {'falta o valor' if isinstance(e, KeyError) else e}.")
    for k, partes in fatura.items():
        por(k, "gasto", "Fatura do cartão", sum(v for _, v in partes), partes=sorted(partes, key=lambda p: p[1]))
    return itens


def _regra_meta(dec: list[dict], hoje: date, fim: date, avisos: list[str]) -> dict | None:
    """A meta que leva o que sobra (só uma): {"nome", "regra", "dias", "opcoes"}."""
    regras = [d for d in dec if d.get("tipo") == "plano_meta" and d["valor"].get("regra")]
    if len(regras) > 1:
        avisos.append(f"Só uma meta pode levar o que sobra; valeu '{regras[0]['alvo']}'.")
    if not regras:
        return None
    v, alvo = regras[0]["valor"], str(regras[0]["alvo"])
    try:
        dias = ocorrencias({"dia": 31, **v}, hoje + UM, fim)
    except ValueError as e:
        avisos.append(f"A meta '{alvo}' ficou fora: {e}.")
        return None
    regra = str(v["regra"])
    if regra not in ("sobra_zero", "maximo", "fixo") or (regra == "fixo" and not v.get("valor")):
        avisos.append(f"A meta '{alvo}' ficou fora: use a regra sobra_zero, maximo ou fixo (com valor).")
        return None
    return {"nome": alvo, "regra": regra, "folga": float(v.get("folga") or 0), "valor": float(v.get("valor") or 0), "dias": dias,
            "opcoes": [float(x) for x in v.get("opcoes") or []]}


def _saldos(abre: float, de: date, ate: date, delta: dict[str, float]) -> dict[str, float]:
    s, out, d = abre, {}, de
    while d <= ate:
        s += delta.get(d.isoformat(), 0.0)
        out[d.isoformat()] = s
        d += UM
    return out


def _depositos(meta: dict, regra: str, valor: float, folga: float, saldos: dict[str, float], abre: float,
               piso: dict[str, float]) -> dict[str, float]:
    """Quanto a meta leva em cada dia dela. sobra_zero: o que entrou menos o que saiu no mês,
    ou menos, se fosse faltar depois mesmo segurando as outras coisas (`piso`). maximo: tudo que não vai faltar em
    nenhum dia depois. fixo: sempre `valor`."""
    dias = [d.isoformat() for d in meta["dias"]]
    if regra == "fixo":
        return {d: valor for d in dias}
    if regra == "sobra_zero":
        fim_de = {}
        for d, s in saldos.items():
            fim_de[d[:7]] = s
        ks = list(fim_de)
        antes = {k: fim_de[ks[i - 1]] if i else abre for i, k in enumerate(ks)}
    menor, m, base = {}, float("inf"), piso if regra == "sobra_zero" else saldos
    for d in reversed(base):
        menor[d] = m = min(m, base[d])
    out, ja = {}, 0.0
    if regra == "sobra_zero":
        for d in dias:
            out[d] = max(0.0, round(min(fim_de[d[:7]] - antes[d[:7]], menor[d] - folga - ja), 2))
            ja += out[d]
        return out
    for d in dias:
        out[d] = float(max(0, floor((menor[d] - folga - ja) / 10 + 1e-9) * 10))
        ja += out[d]
    return out


def _rotulo_regra(regra: str, valor: float, folga: float) -> str:
    r = lambda v: f"R$ {v:,.0f}".replace(",", ".")
    return {"sobra_zero": "Sobra zero no mês", "fixo": f"{r(valor)} por mês",
            "maximo": "O máximo possível" + (f", com folga de {r(folga)}" if folga else "")}[regra]


def visao_mensal(dados: dict, hoje: date) -> dict:
    """Meses reais (até 6, contando o atual) e o plano dos próximos `plano_meses`, com cada combinação de gasto livre e regra de meta."""
    prem, dec, avisos = ler_premissas(dados["premissa"]), ler_decisoes(dados["decisao"]), []
    ap, reserva = apelidos(dec), float(prem["reserva_minima_brl"])
    nome = lambda s: next((v for k, v in ap if k in chave_descricao(s) or k in s.lower()), s[:1].upper() + s[1:])
    de = date.fromisoformat(primeiro_mes(dados, hoje) + "-01")
    fim = _fim_mes(*_mais(hoje.year, hoje.month, int(prem["plano_meses"])))
    alem = _fim_mes(*_mais(fim.year, fim.month, 1))   # um mês a mais, escondido: o "máximo" não pode deixar faltar logo depois do fim
    real = _realizado(dados, de, hoje, dec, nome)
    # o saldo de hoje vem do banco; o de abertura é ele menos tudo que passou
    agora = calcular(dados, hoje)
    avisos += [a for a in agora["avisos"] if "ainda não apareceu no extrato" in a]
    abre = round(agora["saldo_caixa"] - sum(i["valor"] for i in real), 2)
    k0, inicio = hoje.isoformat()[:7], str(prem["plano_livre_inicio"] or "")[:7]
    usou = lambda k: outras_coisas(dados, dec, agora["contas_detectadas"], date.fromisoformat(k + "-01"), _fim_mes(int(k[:4]), int(k[5:])), hoje, ocorrencias, nome)
    atual, tetos0 = usou(k0), _tetos_do_mes(dec, k0)
    segue = bool(tetos0) or not inicio or k0 >= inicio
    usado, ultimo_dia = atual["usado"] if segue else 0.0, _fim_mes(hoje.year, hoje.month) == hoje
    plano = _planejado(dados, hoje, alem, prem, dec, nome, avisos, atual["feitos"], atual["a_sair"])
    plano = [i for i in plano if not (i.get("teto") and i["data"][:7] == k0)]
    antes = 0.0
    for d, resta in _resta(tetos0, usado, hoje):   # do teto deste mês só vale o que ainda não foi gasto
        plano.append({"data": d, "grupo": "gasto", "nome": "Outras coisas, o que resta", "valor": round(antes - resta, 2), "parte": None, "extra": False, "teto": True})
        antes = resta
    base = defaultdict(float)
    for i in real + plano:
        base[i["data"]] += i["valor"]

    meses: dict[str, dict] = {}
    a, m = de.year, de.month
    while (a, m) <= (fim.year, fim.month):
        k = f"{a}-{m:02d}"
        meses[k] = {"mes": k, "situacao": "real" if k < hoje.isoformat()[:7] else "em andamento" if k == hoje.isoformat()[:7] else "plano",
                    "entra": 0.0, "extra": 0.0, "gasto": 0.0, "meta": 0.0, "g": {"entra": {}, "gasto": {}, "meta": {}}, "teto": 0.0}
        a, m = _mais(a, m, 1)
    for i in real + plano:
        x = meses.get(i["data"][:7])
        if not x or i["grupo"] == "propria":
            continue
        x[i["grupo"]] += i["valor"]
        x["extra"] += i["valor"] if i["extra"] else 0
        x["teto"] += i["valor"] if i.get("teto") else 0
        o = x["g"][i["grupo"]].setdefault(i["nome"], {"valor": 0.0, "partes": {}, "extra": False})
        o["valor"] += i["valor"]
        o["extra"] |= i["extra"]
        for n, v in i.get("partes") or ([[i["parte"], i["valor"]]] if i["parte"] else []):
            o["partes"][n] = o["partes"].get(n, 0.0) + v
    for x in meses.values():
        x["detalhe"] = {g: _detalhe(por, x["entra"] if g == "entra" else 0) for g, por in x.pop("g").items()}
        x.update({c: round(x[c], 2) for c in ("entra", "extra", "gasto", "meta", "teto")})

    meta, padrao_livre = _regra_meta(dec, hoje, fim, avisos), float(prem["plano_livre_mensal_brl"])
    livres = sorted({*map(float, LIVRES), padrao_livre})
    regras = [("nenhuma", 0.0, 0.0)]
    if meta:
        escolhida = (meta["regra"], meta["valor"] if meta["regra"] == "fixo" else 0.0, meta["folga"] if meta["regra"] == "maximo" else 0.0)
        regras = [escolhida] + [r for r in [("sobra_zero", 0.0, 0.0), ("maximo", 0.0, 0.0), ("maximo", 0.0, float(FOLGA)),
                                            *(("fixo", o, 0.0) for o in meta["opcoes"])] if r != escolhida]
    com_livre = {k for k, x in meses.items() if x["situacao"] == "plano" and not x["teto"]}
    if segue and not tetos0 and not ultimo_dia:
        com_livre.add(k0)
    if fim.isoformat()[:7] in com_livre:
        com_livre.add(alem.isoformat()[:7])
    cortes = {k: [c for c in _cortes([i for i in plano if i["data"][:7] == k]) if c > hoje.isoformat()] for k in com_livre}
    compras = [c for c in ler_compras(dados.get("compra", [])) if c["status"] == "planejada" and c["data"] and c["valor"] and c["data"] <= fim.isoformat()]
    metas: dict[str, float] = defaultdict(float)
    tetos: dict[str, list] = defaultdict(list)
    for i in plano:
        if i["grupo"] == "meta" and i["data"] <= fim.isoformat():
            metas[i["nome"]] -= i["valor"]
        if i.get("teto"):
            tetos[i["data"][:7]].append((i["data"], (tetos[i["data"][:7]][-1][1] if tetos[i["data"][:7]] else 0) - i["valor"]))
    ja = {**dados, "compra": [{**c, "data": (hoje + UM).isoformat()} if c.get("data") and str(c.get("status") or "").lower() != "comprada" else c
                              for c in dados.get("compra", [])]}   # e se tudo fosse comprado já?
    antecipa = defaultdict(float)
    for sinal, itens in ((-1, plano), (1, _planejado(ja, hoje, alem, prem, dec, nome, [], atual["feitos"], atual["a_sair"]))):
        for i in itens:
            if i.get("teto"):
                continue   # igual nos dois
            antecipa[i["data"]] += sinal * i["valor"]
    cenarios, por_dia = {}, {}
    for l in livres:
        livre_mes = {k: max(0.0, l - usado) if k == k0 else l for k in sorted(com_livre)}
        ritmo = {k: _ritmo(k, l, cortes[k], None, l - livre_mes[k]) for k in com_livre} if l else {}
        s0 = _saldos(abre, de, alem, _soma(base, _gastos_livres(ritmo)))
        piso = _saldos(abre, de, alem, _soma(base, {_fim_mes(int(k[:4]), int(k[5:])).isoformat(): -v for k, v in livre_mes.items()}))
        for n, (regra, valor, folga) in enumerate(regras):
            dep = _depositos(meta, regra, valor, folga + reserva, s0, abre, piso) if meta else {}
            sem_livre = _soma(base, {d: -v for d, v in dep.items()})
            s1 = _saldos(abre, de, alem, sem_livre)
            limites, ja_foi = {}, reserva
            for k, v in livre_mes.items() if l else ():   # os meses anteriores já gastaram o deles
                limites[k] = _ritmo(k, l, cortes[k], {d: x - ja_foi for d, x in s1.items()}, l - v)
                ja_foi += v
            delta = _soma(sem_livre, _gastos_livres(limites))
            s = _saldos(abre, de, alem, delta)
            linhas, ini = [], abre
            for k in meses:
                do_mes = {d: v for d, v in s.items() if d[:7] == k}
                dia, ult = min(do_mes, key=do_mes.get), list(do_mes.values())[-1]
                linhas.append({"ini": round(ini, 2), "fim": round(ult, 2), "min": round(do_mes[dia], 2), "dia": dia,
                               "livre": round(livre_mes.get(k, 0.0), 2), "dep": round(sum(v for d, v in dep.items() if d[:7] == k), 2)})
                ini = ult
            futuro = {d: v for d, v in s.items() if hoje.isoformat() < d <= fim.isoformat()}
            dia = min(futuro, key=futuro.get)
            if l == padrao_livre and n == 0:   # o plano gravado, dia a dia: é o que a aba Forecasting mostra
                por_dia = {"saldo": {d: round(v, 2) for d, v in futuro.items()}, "itens": sorted(
                    [{"data": i["data"], "descricao": "Outras coisas, até o limite" if i.get("teto") else i["nome"], "valor": i["valor"],
                      "tipo": "livre" if i.get("teto") else "entrada" if i["grupo"] == "entra" else "meta" if i["grupo"] == "meta"
                      else "fatura" if i["nome"] == "Fatura do cartão" else "compra" if i["nome"].split(" 1/")[0] in {c["nome"] for c in compras} else "conta",
                      "partes": i.get("partes") or []} for i in plano if i["data"] in futuro and abs(i["valor"]) >= 0.005]
                    + [{"data": d, "descricao": "Outras coisas, até o limite", "valor": round(v, 2), "tipo": "livre", "partes": []}
                       for d, v in _gastos_livres(limites).items() if d in futuro and v < -0.005]
                    + [{"data": d, "descricao": meta["nome"], "valor": -round(v, 2), "tipo": "meta", "partes": []}
                       for d, v in dep.items() if d in futuro and v >= 0.005], key=lambda i: (i["data"], i["valor"]))}
            cenarios[f"{l:g}|{n}"] = {"meses": linhas, "min": round(futuro[dia], 2), "dia": dia}
            junto = _saldos(abre, de, alem, _soma(delta, antecipa))
            pior = min((d for d in junto if d in futuro), key=junto.get)
            cenarios[f"{l:g}|{n}"]["estrategia"] = _estrategia(
                meses, linhas, {k: v for k, v in limites.items() if k in meses}, tetos, compras, metas, meta and meta["nome"], regra,
                (futuro[dia], dia), (junto[pior], pior), reserva, l,
                _mes_atual(k0, tetos0[-1][1] if tetos0 else l, atual["usado"], tetos.get(k0) or limites.get(k0, [])) if segue and (tetos0 or l) else None)
    reais = [d for d in cenarios[f"{padrao_livre:g}|0"]["meses"] if d["dia"] <= hoje.isoformat()]
    if reais and min(x["min"] for x in reais) < -0.005:
        p = min(reais, key=lambda x: x["min"])
        avisos.append(f"Somando os lançamentos, a conta teria ficado negativa em {p['dia']}. Se isso não aconteceu, a fonte deixou de trazer "
                      "algum lançamento; confira com o extrato do banco.")
    p = "{}-{:02d}".format(*_mais(hoje.year, hoje.month, -1))
    tp, passado = _tetos_do_mes(dec, p), None
    if p in meses and (tp or padrao_livre and inicio and p >= inicio):
        passado = _mes_atual(p, tp[-1][1] if tp else padrao_livre, usou(p)["usado"], [])
    return {"outras_coisas": {k: v for k, v in atual.items() if k not in ("feitos", "a_sair")} if segue else None, "mes_passado": passado,
            "meses": list(meses.values()), "abre": abre, "livres": livres, "livre_padrao": padrao_livre, "reserva": reserva,
            "meta": meta and meta["nome"], "regras": [_rotulo_regra(*r) for r in regras] if meta else [],
            "cenarios": cenarios, "dia_a_dia": por_dia, "tem_regras": any(d.get("tipo") in ("plano_gasto", "plano_meta") for d in dec), "avisos": avisos}


def _soma(*deltas: dict[str, float]) -> dict[str, float]:
    out = defaultdict(float)
    for d in deltas:
        for k, v in d.items():
            out[k] += v
    return out


def _tetos_do_mes(dec: list[dict], k: str) -> list[tuple[str, float]]:
    """Tetos de `plano_gasto` do mês inteiro, acumulados por data (200 até o dia 10 e 300 até o fim = 200, 500)."""
    ini, itens = date.fromisoformat(k + "-01"), []
    for d in dec:
        if d.get("tipo") == "plano_gasto" and d["valor"].get("teto") and d["valor"].get("valor"):
            try:
                itens += [(x.isoformat(), abs(float(d["valor"]["valor"]))) for x in ocorrencias(d["valor"], ini, _fim_mes(ini.year, ini.month))]
            except ValueError:
                continue
    out, s = [], 0.0
    for d, v in sorted(itens):
        s += v
        out.append((d, s))
    return out


def _resta(tetos: list[tuple[str, float]], usado: float, hoje: date) -> list[tuple[str, float]]:
    return [(d, round(max(0.0, v - usado), 2)) for d, v in tetos if d > hoje.isoformat()]


def _mes_atual(k: str, limite: float, usado: float, resta: list[tuple[str, float]]) -> dict:
    """Previsto x gasto em "outras coisas" num mês."""
    return {"mes": k, "limite": round(limite, 2), "usado": usado, "passou": round(max(0.0, usado - limite), 2), "resta": [[d, round(v, 2)] for d, v in resta]}


def _cortes(itens: list[dict]) -> list[str]:
    """Véspera de cada entrada grande do mês (10% ou mais): até ali o dinheiro é o que sobrou da anterior."""
    entra = defaultdict(float)
    for i in itens:
        if i["grupo"] == "entra":
            entra[i["data"]] += i["valor"]
    v = [(date.fromisoformat(d) - UM).isoformat() for d, x in sorted(entra.items()) if x >= 0.1 * sum(entra.values())]
    return [c for c in v if entra and c[:7] == itens[0]["data"][:7]]


def _ritmo(k: str, total: float, cortes: list[str], saldos: dict[str, float] | None,
           usado: float = 0.0) -> list[tuple[str, float]]:
    """Quanto do gasto livre do mês pode ter saído até cada véspera de entrada (acumulado) e no fim do mês. Parte do ritmo igual por
    dia e, com `saldos` (sem o gasto livre), reduz ao que não deixa faltar antes da próxima entrada. `usado`: o que o mês já gastou."""
    ult = _fim_mes(int(k[:4]), int(k[5:7])).isoformat()
    out = []
    for c in cortes:
        v = total * int(c[8:]) / int(ult[8:]) - usado
        if saldos is not None:
            v = min(v, min(s for d, s in saldos.items() if c <= d <= ult))
        out.append((c, float(max(out[-1][1] if out else 0, floor(v / 10 + 1e-9) * 10))))
    return [x for x in out if x[0] != ult] + [(ult, max(0.0, total - usado))]


def _gastos_livres(ritmo: dict[str, list[tuple[str, float]]]) -> dict[str, float]:
    out = {}
    for passos in ritmo.values():
        antes = 0.0
        for d, v in passos:
            out[d], antes = antes - v, v
    return out


def _estrategia(meses, linhas, limites, tetos, compras, metas, nome_meta, regra, menor, junto, reserva, livre, atual) -> dict:
    """Resumo em frases, sempre calculado: cabe ou não, por que as datas importam, quanto sobra para outras coisas e quanto vai para metas."""
    r = lambda v: ("-" if v < -0.5 else "") + f"R$ {abs(v):,.0f}".replace(",", ".")
    dm, nm = lambda d: f"{d[8:]}/{d[5:7]}", lambda k: MESES[int(k[5:7]) - 1]
    ok, ult, itens, rec = menor[0] >= reserva - 0.005, nm(list(meses)[-1]), [], []
    n, total = len(compras), sum(c["valor"] for c in compras)
    lista = f"as {n} compras da lista ({r(total)})" if n > 1 else f"a compra da lista ({r(total)})" if n else ""
    if ok:
        titulo = f"Dá para fazer {lista}, respeitando as datas." if n else "O plano fecha."
        if livre and limites:
            itens.append(f"Além delas, cabem até {r(livre)} por mês em outras coisas, a partir de {nm(min(limites))}." if n else f"Cabem até {r(livre)} por mês em outras coisas, a partir de {nm(min(limites))}.")
        itens.append(f"O saldo não fica abaixo de {r(menor[0])} até {ult}. O dia mais apertado é {dm(menor[1])}.")
    else:
        titulo = "Com essa escolha, falta dinheiro."
        itens.append(f"O saldo chega a {r(menor[0])} em {dm(menor[1])}.")
    if n and ok:
        itens.append(f"As datas importam: se tudo fosse comprado agora, o saldo chegaria a {r(junto[0])} em {dm(junto[1])}." if junto[0] < reserva - 0.005 else
                     f"Há folga nas datas: mesmo comprando tudo agora, o saldo não passaria de {r(junto[0])} para baixo.")
    guarda = dict(metas)
    dep = sum(l["dep"] for l in linhas)
    if dep:
        guarda[nome_meta] = guarda.get(nome_meta, 0.0) + dep
    if guarda:
        itens.append(f"Até {ult} vão {r(sum(guarda.values()))} para metas: " + "; ".join(f"{a}, {r(v)}" for a, v in guarda.items()) + ".")
    if atual and atual["passou"]:
        guarda_menos = regra != "fixo" and any(l["dep"] for m, l in zip(meses, linhas) if m == atual["mes"])
        rec.append(f"Você passou {r(atual['passou'])} do limite de {nm(atual['mes'])}. Segure as outras coisas até o mês virar; "
                   + (f"{nome_meta} já guarda menos neste mês por causa disso." if guarda_menos else "o que passou já foi descontado dos próximos meses."))
    lim = [{"mes": k, "resta": bool(atual) and k == atual["mes"], "texto": "; ".join([f"{r(v)} até {dm(d)}" for d, v in p[:-1]] + [f"{r(p[-1][1])} no mês"])}
           for k, p in sorted({**tetos, **limites}.items()) if k in meses]
    if ok:
        if livre or tetos:
            rec.append("Gaste com outras coisas só até o limite de cada data abaixo. O que passar disso falta antes da próxima entrada.")
        if dep:
            rec.append(f"Guarde em {nome_meta} no fim do mês, depois de conferir o saldo. Se um gasto passar do previsto, guarde menos naquele mês, em vez de jogar no cartão.")
            if menor[0] - reserva < 100:
                mes = next(nm(m) for m, l in zip(meses, linhas) if l["dep"])
                rec.append(f"A folga é pequena. Guardar {r(FOLGA)} a menos em {mes}, uma vez só, deixa essa sobra na conta em todos os meses seguintes.")
        com = sum(1 for l in linhas if l["livre"])
        if dep and com and regra != "fixo":
            rec.append(f"Cada R$ 100 por mês que você não gastar com outras coisas vira cerca de {r(100 * com)} a mais em {nome_meta} até {ult}.")
    else:
        antes = [c for c in compras if c["data"] <= menor[1]]
        maior = max(antes, key=lambda c: c["valor"])["nome"] if antes else ""
        op = ([f"guarde menos em {nome_meta}"] if any(l["dep"] and m < menor[1][:7] for m, l in zip(meses, linhas)) else []) + ["gaste menos com outras coisas" if livre else "reveja os gastos planejados"]
        op += [f"adie a maior compra antes dessa data ({maior})"] if maior else []
        rec.append("Para fechar, " + (", ".join(op[:-1]) + " ou " + op[-1] if len(op) > 1 else op[0]) + ".")
    real = [-m["gasto"] for m in meses.values() if m["situacao"] == "real"]
    plano = [l["livre"] - m["gasto"] for m, l in zip(meses.values(), linhas) if m["situacao"] == "plano"]
    if real and plano and sum(plano) / len(plano) < 0.9 * sum(real) / len(real):
        rec.append(f"Atenção: o plano prevê {r(sum(plano) / len(plano))} de gastos por mês, e a média dos últimos {len(real)} meses fechados foi "
                   f"{r(sum(real) / len(real))}. Ele só se cumpre se os gastos fora do plano caírem.")
    return {"ok": ok, "titulo": titulo, "pontos": itens, "recomendacao": rec, "limites": lim, "mes_atual": atual}


def _detalhe(por: dict, total: float, partes: int = 8) -> list[dict]:
    """Linhas do mês, da maior para a menor. Entradas miúdas (menos de 10% do que entrou) se juntam em "Outras entradas"."""
    if total:
        miudas = {n: o for n, o in por.items() if not o["extra"] and o["valor"] < total * 0.1}
        if len(miudas) > 1:
            por = {n: o for n, o in por.items() if n not in miudas}
            por["Outras entradas"] = {"valor": sum(o["valor"] for o in miudas.values()), "partes": {n: o["valor"] for n, o in miudas.items()}}
    out = []
    for n, o in sorted(por.items(), key=lambda x: -abs(x[1]["valor"])):
        ps = sorted(o["partes"].items(), key=lambda p: -abs(p[1]))
        if len(ps) > partes and n != "Fatura do cartão":
            ps = ps[:partes] + [(f"Outros {len(ps) - partes} itens", sum(v for _, v in ps[partes:]))]
        out.append({"nome": n, "valor": round(o["valor"], 2), "partes": [] if len(ps) == 1 and ps[0][0] == n else [[a, round(b, 2)] for a, b in ps]})
    return out


def resumo(dados: dict, hoje: date) -> dict:
    """Para o agente (comando `meses`): cada mês com as escolhas gravadas na planilha."""
    v = visao_mensal(dados, hoje)
    c = v["cenarios"][f"{v['livre_padrao']:g}|0"]
    linhas = [{"mes": m["mes"], "situacao": m["situacao"], "entrou": m["entra"], "do_que_entrou_extra": m["extra"],
               "gastos": round(m["gasto"] - x["livre"], 2), "metas": round(m["meta"] - x["dep"], 2), "resultado": round(x["fim"] - x["ini"], 2),
               "terminou_com": x["fim"], "menor_saldo": x["min"], "dia_menor_saldo": x["dia"], "detalhe": m["detalhe"]}
              for m, x in zip(v["meses"], c["meses"])]
    return {"meses": linhas, "menor_saldo_do_plano": {"valor": c["min"], "dia": c["dia"]},
            "meta": v["meta"], "regra_da_meta": v["regras"][0] if v["regras"] else None, "meta_guarda_no_plano": round(sum(x["dep"] for x in c["meses"]), 2),
            "gasto_livre_por_mes": v["livre_padrao"], "estrategia": c["estrategia"], "outras_coisas_deste_mes": v["outras_coisas"],
            "mes_passado": v["mes_passado"], "avisos": v["avisos"], "nada_foi_gravado": True}
