"""VR (cartão de benefício), extração MANUAL: o usuário baixa o extrato do app e o agente importa.

Não há conector para o cartão de benefício: nada aqui entra em app, usa senha ou busca dado sozinho.
O VR não é caixa. Fica nas abas próprias `vr_transacao` e `vr_saldo` e nunca soma no saldo, no "posso gastar" nem no
gasto variável da conta. As regras (para que serve cada seção, recarga, estratégia) são de cada usuário: linhas em `decisao`.

Leitor: extrato em PDF da BIZ (uma seção por arquivo). O extrato traz só data, tipo e valor: não traz o estabelecimento,
a hora, um identificador nem o saldo. Por isso o id é calculado e o saldo é informado pelo usuário.
"""
from __future__ import annotations
import hashlib, json, re, subprocess, unicodedata
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from .decisoes import ler_decisoes

MESES = {m: i for i, m in enumerate("JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ".split(), 1)}
NOMES = ("Refeição", "Alimentação", "Multi", "Gift card")   # só a grafia; o que cada uma compra é regra do usuário
_DIA = re.compile(r"^(\d{1,2}) ([A-Z]{3}) (\d{4})$")
_MOV = re.compile(r"^(.*?\S)\s+R\$\s*([\d.]+,\d{2})$")
_PERIODO = re.compile(r"(\d{1,2}) DE (\S+) DE (\d{4}) a (\d{1,2}) DE (\S+) DE (\d{4})", re.I)
DIAS_EXTRATO_VELHO = 8


def chave(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def nome_secao(s: str, conhecidas=()) -> str:
    return next((n for n in (*conhecidas, *NOMES) if chave(n) == chave(s)), str(s).strip())


def _tipo(desc: str) -> tuple[str, int] | None:
    """(tipo, sinal) de um lançamento, ou None se o texto não for conhecido (aí o importador para, não adivinha)."""
    c = chave(desc)
    if "cancelamento" in c:
        return ("estorno", 1) if c.endswith("credito") else None
    for inicio, r in (("recarga", ("recarga", 1)), ("transferencia credito", ("transferencia", 1)),
                      ("transferencia debito", ("transferencia", -1)), ("debito a vista", ("compra", -1))):
        if c.startswith(inicio):
            return r
    return None


def texto_do_pdf(arquivo: str) -> str:
    """Usa o `pdftotext` (poppler) ou, sem ele, o pacote pypdf. Arquivo .txt é lido como está."""
    if str(arquivo).lower().endswith(".txt"):
        return Path(arquivo).read_text()
    try:
        return subprocess.run(["pdftotext", "-layout", str(arquivo), "-"], capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError("para ler o PDF instale o poppler (`pdftotext`) ou o pacote pypdf") from None
        return "\n".join(p.extract_text(extraction_mode="layout") for p in PdfReader(str(arquivo)).pages)
    except subprocess.CalledProcessError:
        raise RuntimeError("não consegui abrir o PDF: baixe o extrato de novo no app") from None


def ler_extrato(texto: str, secao: str) -> dict:
    """Texto do extrato -> período e linhas de `vr_transacao`. Se algum valor não for reconhecido, para com erro."""
    p = _PERIODO.search(texto)
    if not p or "Movimenta" not in texto:
        raise RuntimeError(f"{secao}: não parece um extrato do período (falta o período ou as movimentações)")
    d = lambda a, m, y: date(int(y), MESES[chave(m)[:3].upper()], int(a)).isoformat()
    de, ate = d(*p.groups()[:3]), d(*p.groups()[3:])
    corpo, dia, linhas, vistos, estranhas = texto.split("Movimenta", 1)[1], None, [], Counter(), []
    for bruta in corpo.splitlines():
        l = bruta.strip()
        if m := _DIA.match(l):
            dia = d(*m.groups()) if m.group(2) in MESES else None
            continue
        if "R$" not in l:
            continue
        m = _MOV.match(l)
        t = _tipo(m.group(1)) if m else None
        if not t or not dia:
            estranhas.append(l)
            continue
        desc = re.sub(r"\s+", " ", m.group(1))
        valor = t[1] * float(m.group(2).replace(".", "").replace(",", "."))
        base = f"{chave(secao)}|{dia}|{chave(desc)}|{valor:.2f}"
        vistos[base] += 1   # duas compras iguais no mesmo dia são duas compras
        linhas.append({"id_externo": "vr-" + hashlib.sha256(f"{base}|{vistos[base]}".encode()).hexdigest()[:16],
                       "secao": secao, "data": dia, "descricao": desc, "valor": valor, "tipo": t[0]})
    if estranhas:
        raise RuntimeError(f"{secao}: {len(estranhas)} lançamento(s) que não sei ler, nada foi importado: " + "; ".join(estranhas[:5]))
    # o PDF só cita a seção na linha da recarga: serve para pegar arquivo trocado, não para adivinhar a seção
    citadas = {n for n in NOMES for l in linhas if l["tipo"] == "recarga" and f" {chave(n)} " in f" {chave(l['descricao'])} "}
    if citadas and nome_secao(secao) in NOMES and nome_secao(secao) not in citadas:
        raise RuntimeError(f"{secao}: a recarga deste extrato é de {', '.join(sorted(citadas))}; confira se o arquivo é o da seção certa")
    return {"secao": secao, "de": de, "ate": ate, "linhas": linhas}


def _ditas(dados: dict, tipo: str) -> dict[str, dict]:
    return {str(d["alvo"]): d["valor"] for d in ler_decisoes(dados.get("decisao", [])) if d.get("tipo") == tipo}


def _secoes_ditas(dados: dict) -> dict[str, dict]:
    return _ditas(dados, "vr_secao")


def _pares(textos: list[str], uso: str) -> list[tuple[str, str]]:
    if not textos or any("=" not in t for t in textos):
        raise RuntimeError(f"informe {uso}")
    return [tuple(t.split("=", 1)) for t in textos]


def importar(dados: dict, extratos: list[str], agora: str) -> dict:
    """`extratos`: SECAO=ARQUIVO, um por seção. Devolve só as linhas novas; reimportar o mesmo período não duplica."""
    from .pipeline import para_celulas
    conhecidas = list(_secoes_ditas(dados))
    ja = dados.get("vr_transacao", [])
    ids, novas, resumo, sumiram = {str(l["id_externo"]) for l in ja}, [], [], []
    for s, arq in _pares(extratos, "--extrato SECAO=ARQUIVO.pdf (um por seção)"):
        e = ler_extrato(texto_do_pdf(arq), nome_secao(s, conhecidas))
        vistas = {l["id_externo"] for l in e["linhas"]}
        n = [l | {"visto_primeira_vez": agora} for l in e["linhas"] if l["id_externo"] not in ids]
        ids |= vistas
        novas += n
        falta = [{k: l[k] for k in ("id_externo", "secao", "data", "descricao", "valor")} for l in ja
                 if chave(l["secao"]) == chave(e["secao"]) and e["de"] <= str(l["data"])[:10] <= e["ate"] and str(l["id_externo"]) not in vistas]
        sumiram += falta
        resumo.append({"secao": e["secao"], "de": e["de"], "ate": e["ate"], "lidas": len(e["linhas"]), "novas": len(n),
                       "entrou": round(sum(l["valor"] for l in e["linhas"] if l["valor"] > 0), 2),
                       "saiu": round(sum(l["valor"] for l in e["linhas"] if l["valor"] < 0), 2)})
    novas.sort(key=lambda l: (l["data"], l["secao"]))
    return {"aba": "vr_transacao", "proxima_linha": len(ja) + 2, "extratos": resumo,
            "acrescentar_linhas": para_celulas("vr_transacao", novas),
            "sumiram_do_extrato": sumiram,   # estão na planilha, no período do arquivo, mas o extrato não traz mais
            "avisos": _transferencias_soltas(ja + novas), "nada_foi_gravado": True}


def linhas_saldo(dados: dict, saldos: list[str], dia: str) -> dict:
    """`saldos`: SECAO=VALOR, como o app mostra no momento em que o extrato foi gerado."""
    from .pipeline import para_celulas
    ls = []
    for s, v in _pares(saldos, "--saldo SECAO=VALOR (ex.: Refeição=123.45)"):
        v = v.strip().replace("R$", "").strip()
        try:
            n = float(v.replace(".", "").replace(",", ".") if "," in v else v)
        except ValueError:
            raise RuntimeError(f"não entendi o valor {v!r}") from None
        ls.append({"secao": nome_secao(s, list(_secoes_ditas(dados))), "informado_em": dia, "saldo": n})
    return {"aba": "vr_saldo", "proxima_linha": len(dados.get("vr_saldo", [])) + 2,
            "acrescentar_linhas": para_celulas("vr_saldo", ls), "nada_foi_gravado": True}


def _transferencias_soltas(linhas: list[dict]) -> list[str]:
    """Transferência entre seções sai de uma e entra na outra: se só um lado aparece, falta o extrato da outra seção."""
    c: Counter = Counter()
    for l in linhas:
        if l["tipo"] == "transferencia":
            c[(str(l["data"])[:10], round(abs(float(l["valor"])), 2))] += 1 if float(l["valor"]) > 0 else -1
    return [f"Transferência de R$ {v:.2f} em {d[8:10]}/{d[5:7]} só aparece de um lado: falta o extrato da outra seção"
            for (d, v), n in sorted(c.items()) if n]


def _recargas(linhas: list[dict]) -> list[date]:
    """Dias de recarga; seções recarregadas com até 3 dias de diferença contam como a mesma recarga."""
    out: list[date] = []
    for d in sorted({date.fromisoformat(str(l["data"])[:10]) for l in linhas if l["tipo"] == "recarga"}):
        if not out or (d - out[-1]).days > 3:
            out.append(d)
    return out


def _recarga_do_ciclo(linhas: list[dict], de: str, ate: str, dita: float | None = None) -> float:
    """Quanto a seção recebeu no ciclo, somando recarga extra. Sem recarga no ciclo: a dita, a anterior ou a primeira vista."""
    rec = [(str(l["data"])[:10], float(l["valor"])) for l in linhas if l["tipo"] == "recarga"]
    if v := sum(x for d, x in rec if de <= d <= ate):
        return round(v, 2)
    if dita or not rec:
        return dita or 0.0
    ini = [d.isoformat() for d in _recargas(linhas)] + ["9999"]
    grupos = [(a, round(sum(x for d, x in rec if a <= d < b), 2)) for a, b in zip(ini, ini[1:])]
    return next((v for a, v in reversed(grupos) if a < de), grupos[0][1])


def _proxima(recargas: list[date], dia_dito, hoje: date) -> tuple[date | None, str]:
    if dia_dito:
        import calendar
        a, m = hoje.year, hoje.month
        while True:
            d = date(a, m, min(int(dia_dito), calendar.monthrange(a, m)[1]))
            if d > hoje:
                return d, "dita por você"
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    if len(recargas) < 2:
        return None, ""
    passo = round(median((b - a).days for a, b in zip(recargas, recargas[1:])))
    d = recargas[-1]
    while d <= hoje:
        d += timedelta(days=passo)
    return d, "estimada pelas recargas anteriores"


def _saldo(linhas: list[dict], informados: list[dict]) -> dict:
    """Com saldo informado: ele mais o que veio depois. Sem: o mínimo possível (o saldo da seção nunca fica negativo)."""
    if informados:
        s = max(informados, key=lambda x: str(x["informado_em"]))
        d0 = str(s["informado_em"])[:10]
        # do mesmo dia só conta o que apareceu num extrato importado em dia posterior
        dep = [l for l in linhas if str(l["data"])[:10] > d0
               or (str(l["data"])[:10] == d0 and str(l.get("visto_primeira_vez") or "")[:10] > d0)]
        return {"saldo": round(float(s["saldo"]) + sum(float(l["valor"]) for l in dep), 2), "saldo_origem": "informado", "saldo_de": d0}
    ac = menor = 0.0
    for l in sorted(linhas, key=lambda l: (str(l["data"])[:10], -float(l["valor"]))):   # no mesmo dia, entradas antes: mínimo seguro
        ac += float(l["valor"])
        menor = min(menor, ac)
    return {"saldo": round(ac - menor, 2), "saldo_origem": "minimo", "saldo_de": ""}


def usa_vr(dados: dict) -> bool | None:
    """True se há VR configurado ou importado, False se o usuário disse que não tem, None se ainda não respondeu."""
    p = {str(l.get("chave")): chave(l.get("valor", "")) for l in dados.get("premissa", [])}
    if p.get("vr_usa") in ("nao", "n", "0", "false"):
        return False
    return True if dados.get("vr_transacao") or _secoes_ditas(dados) else None


SEM_REGRA = "Sem regra"


def _categorias(dados: dict, secoes: list[str]) -> tuple[list[dict], list[str]]:
    """Categorias ditas pelo usuário (`vr_categoria`), na ordem em que são testadas. Sem nenhuma, cada seção é uma categoria."""
    out, erros = [], []
    for nome, r in _ditas(dados, "vr_categoria").items():
        c = {"nome": nome, "secoes": [nome_secao(s, secoes) for s in r.get("secoes", secoes)], "a_confirmar": str(r.get("a_confirmar") or ""),
             "ordem": float(r.get("ordem", 99))} | {k: float(r[k]) if r.get(k) not in (None, "") else None
                                                   for k in ("pct_recarga", "valor_min", "valor_max", "reserva")}
        c["reserva_de"] = [nome_secao(s, secoes) for s in r.get("reserva_de", c["secoes"])]
        erros += [f"{nome}: a regra cita a seção {s}, que não está configurada" for s in dict.fromkeys(c["secoes"] + c["reserva_de"]) if s not in secoes]
        out.append(c)
    out.sort(key=lambda c: c["ordem"])
    return out or [{"nome": s, "secoes": [s], "pct_recarga": None, "valor_min": None, "valor_max": None, "reserva": None,
                    "reserva_de": [], "a_confirmar": "", "ordem": 0.0} for s in secoes], erros


def _canceladas(linhas: list[dict]) -> set[str]:
    """Ids da compra e do cancelamento que se anulam (mesma seção e valor, compra no mesmo dia ou antes)."""
    fora: set[str] = set()
    for e in (l for l in linhas if l["tipo"] == "estorno"):
        c = max((l for l in linhas if l["tipo"] == "compra" and l["id_externo"] not in fora and chave(l["secao"]) == chave(e["secao"])
                 and abs(float(l["valor"]) + float(e["valor"])) < .005 and str(l["data"]) <= str(e["data"])), key=lambda l: str(l["data"]), default=None)
        if c:
            fora |= {c["id_externo"], e["id_externo"]}
    return fora


def _classificar(linhas: list[dict], cats: list[dict], ciclos: list[dict], recarga, ditas: dict, secoes: list[str]) -> dict[str, str]:
    """id -> categoria. O extrato não diz o que foi comprado: vale a regra do usuário, testada na ordem.

    `pct_recarga` é a cota do ciclo: a compra que não cabe no que resta da cota segue para a próxima categoria.
    O que o usuário disse de uma compra (`vr_categoria_compra`) vale mais que a regra e consome a cota primeiro."""
    out, nomes = {}, {chave(c["nome"]): c["nome"] for c in cats}
    for ci in ciclos:
        ls = sorted((l for l in linhas if l["tipo"] in ("compra", "estorno") and ci["de"] <= str(l["data"])[:10] <= ci["ate"]),
                    key=lambda l: (str(l["data"]), abs(float(l["valor"])), str(l["id_externo"])))
        resta = {c["nome"]: c["pct_recarga"] / 100 * sum(recarga(s, ci) for s in c["secoes"]) for c in cats if c["pct_recarga"] is not None}
        for dito in (True, False):
            for l in ls:
                i, v, s = l["id_externo"], -float(l["valor"]), nome_secao(l["secao"], secoes)
                if (i in ditas) != dito:
                    continue
                n = nomes.get(chave(ditas[i].get("categoria", ""))) if dito else next(
                    (c["nome"] for c in cats if s in c["secoes"] and abs(v) >= (c["valor_min"] or 0) and (c["valor_max"] is None or abs(v) <= c["valor_max"])
                     and (c["nome"] not in resta or v <= resta[c["nome"]] + .005)), None)
                out[i] = n or SEM_REGRA
                if n in resta:
                    resta[n] -= v
    return out


def _por_semana(v: float | None, dias: int | None) -> float | None:
    return round(max(0.0, v) * 7 / max(7, dias), 2) if v is not None and dias else None   # menos de uma semana: tudo o que resta


def _limites(cats: list[dict], secoes: list[dict], gasto: dict, recarga) -> None:
    """Quanto resta de cada categoria até a recarga, sempre limitado ao dinheiro que há nas seções dela."""
    sec = {s["nome"]: s for s in secoes}
    tem = lambda ns: round(sum(max(0.0, sec[n]["saldo"]) for n in ns if n in sec and sec[n]["saldo"] is not None), 2)
    for c in cats:
        c["gasto_ciclo"] = round(gasto.get(c["nome"], 0), 2)
        c["tipo"] = "cota" if c["pct_recarga"] is not None else "reserva" if c["reserva"] is not None else "resto"
        if c["tipo"] == "cota":
            c["limite"] = round(c["pct_recarga"] / 100 * sum(recarga(s) for s in c["secoes"]), 2)
            c["resta"] = round(max(0.0, min(c["limite"] - c["gasto_ciclo"], tem(c["secoes"]))), 2)
        elif c["tipo"] == "reserva":
            c["limite"], c["resta"] = c["reserva"], round(max(0.0, c["reserva"] - c["gasto_ciclo"]), 2)
    for c in cats:
        if c["tipo"] == "resto":
            sep = sum(o["resta"] for o in cats if o["tipo"] != "resto" and set(o["reserva_de"] if o["tipo"] == "reserva" else o["secoes"]) & set(c["secoes"]))
            c["separado"], c["resta"] = round(sep, 2), round(max(0.0, tem(c["secoes"]) - sep), 2)
            c["limite"] = round(c["resta"] + c["gasto_ciclo"], 2)
        dias = [sec[s]["dias_ate_recarga"] for s in c["secoes"] if s in sec and sec[s]["dias_ate_recarga"]]
        c["por_semana"] = _por_semana(c["resta"], min(dias, default=None)) if c["tipo"] != "reserva" else None


def _semanas(linhas: list[dict], cat: dict, fora: set, nomes: list[str], hoje: date) -> list[dict]:
    """Entradas (recargas) e saídas (compras) por semana, de segunda a domingo. Transferência entre seções não entra."""
    if not linhas:
        return []
    ini = date.fromisoformat(min(str(l["data"])[:10] for l in linhas))
    a, out = ini - timedelta(days=ini.weekday()), []
    while a <= hoje:
        b = a + timedelta(days=6)
        ls = [l for l in linhas if a.isoformat() <= str(l["data"])[:10] <= b.isoformat()]
        por = {n: 0.0 for n in nomes}
        for l in ls:
            if l["tipo"] in ("compra", "estorno") and l["id_externo"] not in fora:
                por[cat[l["id_externo"]]] = por.get(cat[l["id_externo"]], 0) - float(l["valor"])
        e = round(sum(float(l["valor"]) for l in ls if l["tipo"] == "recarga"), 2)
        s = round(sum(por.values()), 2)
        out.append({"de": a.isoformat(), "ate": b.isoformat(), "entrou": e, "saiu": s, "resultado": round(e - s, 2), "por_categoria": {k: round(v, 2) for k, v in por.items()},
                    "situacao": "em andamento" if b >= hoje else "parcial" if a < ini else "completa"})
        a += timedelta(days=7)
    return out


def resumo(dados: dict, hoje: date) -> dict:
    """Tudo o que a aba VR mostra. Só lê; nada daqui volta para o cálculo do caixa."""
    ditas, todas = _secoes_ditas(dados), dados.get("vr_transacao", [])
    linhas = [l for l in todas if str(l["data"])[:10] <= hoje.isoformat()]
    nomes = list(dict.fromkeys([*ditas, *(nome_secao(l["secao"], list(ditas)) for l in linhas)]))
    por = {n: [l for l in linhas if chave(l["secao"]) == chave(n)] for n in nomes}
    dias = [str(l["data"])[:10] for l in linhas]
    rec, vistos = _recargas(linhas), [str(l.get("visto_primeira_vez") or "")[:10] for l in linhas]
    importado = max((v for v in vistos if v), default="")
    # ciclos: de uma recarga até a véspera da próxima; o pedaço antes da primeira recarga é parcial
    ini = [date.fromisoformat(min(dias)), *rec] if dias else []
    ini = sorted(set(ini))
    ciclos = []
    for i, a in enumerate(ini):
        b = ini[i + 1] - timedelta(days=1) if i + 1 < len(ini) else hoje
        gasto = {n: round(-sum(float(l["valor"]) for l in ls if l["tipo"] in ("compra", "estorno")
                               and a.isoformat() <= str(l["data"])[:10] <= b.isoformat()), 2) for n, ls in por.items()}
        ciclos.append({"de": a.isoformat(), "ate": b.isoformat(), "gasto": gasto, "total": round(sum(gasto.values()), 2),
                       "situacao": "em andamento" if i + 1 == len(ini) else "parcial" if a not in rec else "completo"})
    cheios = [c for c in ciclos if c["situacao"] == "completo"]
    pend, avisos, secoes = [], _transferencias_soltas(linhas), []
    sem_saldo: list[str] = []
    por_secao = por
    for n in nomes:
        r, ls = ditas.get(n, {}), por[n]
        prox, origem = _proxima(_recargas(ls) or rec, r.get("recarga_dia"), hoje)
        ult = max((l for l in ls if l["tipo"] == "recarga"), key=lambda l: str(l["data"]), default=None)
        s = {"nome": n, "uso": r.get("uso", ""), "estrategia": r.get("estrategia", ""), "tem_extrato": bool(ls),
             "recarga_valor": float(r["recarga_valor"]) if r.get("recarga_valor") else _recarga_do_ciclo(ls, _recargas(ls)[-1].isoformat(), "9999") if ult else None,
             "recarga_origem": "dita por você" if r.get("recarga_valor") else "vista no extrato" if ult else "",
             "ultima_recarga": str(ult["data"])[:10] if ult else "", "proxima_recarga": prox.isoformat() if prox else "", "proxima_origem": origem,
             "gasto_medio_ciclo": round(sum(c["gasto"][n] for c in cheios) / len(cheios), 2) if cheios and ls else None,
             "gasto_ciclo_atual": ciclos[-1]["gasto"][n] if ciclos and ls else None}
        inf = [x for x in dados.get("vr_saldo", []) if chave(x["secao"]) == chave(n) and str(x["informado_em"])[:10] <= hoje.isoformat()]
        s |= _saldo(ls, inf) if ls or inf else {"saldo": None, "saldo_origem": "", "saldo_de": ""}
        falta = (prox - hoje).days if prox else None
        s["dias_ate_recarga"] = falta
        s["por_dia"] = round(max(0.0, s["saldo"]) / falta, 2) if falta and s["saldo"] is not None else None
        s["por_semana"] = round(7 * s["por_dia"], 2) if s["por_dia"] is not None else None
        secoes.append(s)
        if not s["uso"]:
            pend.append(f"{n}: diga onde ela pode ser usada e para que você quer usá-la")
        elif not s["estrategia"]:
            pend.append(f"{n}: diga para que você quer usá-la")
        if not ls:
            pend.append(f"{n}: ainda sem extrato importado")
        elif s["saldo_origem"] != "informado":
            sem_saldo.append(n)
        elif s["saldo"] < -0.005:
            avisos.append(f"{n}: o saldo calculado ficou negativo; falta um extrato no meio ou o saldo informado está errado")
    if sem_saldo:
        pend.append(f"Informe o saldo que o app mostra em {', '.join(sem_saldo)} (o extrato não traz)")
    cats, erros = _categorias(dados, nomes)
    avisos += erros
    fora = _canceladas(linhas)
    vale = [l for l in linhas if l["id_externo"] not in fora]
    recarga = lambda s, c: _recarga_do_ciclo(por_secao.get(s, []), c["de"], c["ate"], float(ditas.get(s, {}).get("recarga_valor") or 0) or None)
    cat = _classificar(vale, cats, ciclos, recarga, _ditas(dados, "vr_categoria_compra"), nomes)
    for c in ciclos:
        por = {k["nome"]: 0.0 for k in cats}
        for l in vale:
            if l["id_externo"] in cat and c["de"] <= str(l["data"])[:10] <= c["ate"]:
                por[cat[l["id_externo"]]] = por.get(cat[l["id_externo"]], 0) - float(l["valor"])
        c["por_categoria"] = {k: round(v, 2) for k, v in por.items()}
    _limites(cats, secoes, ciclos[-1]["por_categoria"] if ciclos else {}, lambda s: recarga(s, ciclos[-1]) if ciclos else 0)
    pend += [f"{c['nome']}: {c['a_confirmar']}" for c in cats if c["a_confirmar"]]
    if n_sem := sum(v == SEM_REGRA for v in cat.values()):
        pend.append(f"{n_sem} compra(s) não entram em nenhuma categoria: diga em qual, ou crie uma regra")
    if importado and (hoje - date.fromisoformat(importado)).days > DIAS_EXTRATO_VELHO:
        avisos.append(f"Último extrato importado em {importado[8:10]}/{importado[5:7]}: baixe um novo no app e envie")
    est = [d["valor"].get("texto", "") for d in ler_decisoes(dados.get("decisao", [])) if d.get("tipo") == "vr_estrategia"]
    mov = sorted(linhas, key=lambda l: (str(l["data"]), str(l["secao"])), reverse=True)
    return {"hoje": hoje.isoformat(), "usa": usa_vr(dados), "extracao": "manual", "importado_em": importado,
            "periodo": [min(dias), max(dias)] if dias else [], "estrategia": " ".join(e for e in est if e), "secoes": secoes, "ciclos": ciclos,
            "categorias": cats, "categorias_ditas": bool(_ditas(dados, "vr_categoria")),
            "semanas": _semanas(vale, cat, fora, [c["nome"] for c in cats], hoje),
            "movimentos": [{"id": l["id_externo"], "categoria": cat.get(l["id_externo"], ""), "data": str(l["data"])[:10], "secao": nome_secao(l["secao"], list(ditas)), "descricao": l["descricao"],
                            "tipo": l["tipo"], "valor": round(float(l["valor"]), 2)} for l in mov],
            "pendencias": pend, "avisos": avisos, "entra_no_caixa": False}
