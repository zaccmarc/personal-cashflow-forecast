"""VR (cartão de benefício), extração MANUAL: o usuário baixa o extrato do app e o agente importa.

Não há conector para o cartão de benefício: nada aqui entra em app, usa senha ou busca dado sozinho.
O VR não é caixa. Fica na aba própria `vr_transacao` e nunca soma no saldo, no "posso gastar" nem no
gasto variável da conta. As regras (para que serve cada seção, recarga, estratégia) são de cada usuário: linhas em `decisao`.

Leitor: extrato em PDF da BIZ (uma seção por arquivo). O extrato traz só data, tipo e valor: não traz o estabelecimento,
a hora, um identificador nem o saldo. Por isso o id é calculado, e quanto há é a recarga do mês menos as saídas.
"""
from __future__ import annotations
import hashlib, json, re, subprocess, unicodedata
from calendar import monthrange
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


def _secoes_ditas(dados: dict) -> dict[str, dict]:
    return {str(d["alvo"]): d["valor"] for d in ler_decisoes(dados.get("decisao", [])) if d.get("tipo") == "vr_secao"}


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


def _transferencias_soltas(linhas: list[dict]) -> list[str]:
    """Transferência entre seções sai de uma e entra na outra: se só um lado aparece, falta o extrato da outra seção."""
    c: Counter = Counter()
    for l in linhas:
        if l["tipo"] == "transferencia":
            c[(str(l["data"])[:10], round(abs(float(l["valor"])), 2))] += 1 if float(l["valor"]) > 0 else -1
    return [f"Transferência de R$ {v:.2f} em {d[8:10]}/{d[5:7]} só aparece de um lado: falta o extrato da outra seção"
            for (d, v), n in sorted(c.items()) if n]


def _proxima(recargas: list[date], dia_dito, hoje: date) -> tuple[date | None, str]:
    if dia_dito:
        a, m = hoje.year, hoje.month
        while True:
            d = date(a, m, min(int(dia_dito), monthrange(a, m)[1]))
            if d > hoje:
                return d, "dia dito por você"
            a, m = _mais_meses(a, m, 1)
    if len(recargas) < 2:
        return None, ""
    passo = round(median((b - a).days for a, b in zip(recargas, recargas[1:])))
    d = recargas[-1]
    while d <= hoje:
        d += timedelta(days=passo)
    return d, "estimada pelo intervalo entre as recargas anteriores"


def _mais_meses(a: int, m: int, n: int) -> tuple[int, int]:
    k = a * 12 + m - 1 + n
    return k // 12, k % 12 + 1


def _premissas(dados: dict) -> dict[str, str]:
    return {str(l.get("chave")): chave(l.get("valor", "")) for l in dados.get("premissa", [])}


def usa_vr(dados: dict) -> bool | None:
    """True se há VR configurado ou importado, False se o usuário disse que não tem, None se ainda não respondeu."""
    if _premissas(dados).get("vr_usa") in ("nao", "n", "0", "false"):
        return False
    return True if dados.get("vr_transacao") or _secoes_ditas(dados) else None


def _canceladas(linhas: list[dict]) -> set[str]:
    """Ids da compra e do cancelamento que se anulam (mesma seção e valor, compra no mesmo dia ou antes)."""
    fora: set[str] = set()
    for e in (l for l in linhas if l["tipo"] == "estorno"):
        c = max((l for l in linhas if l["tipo"] == "compra" and l["id_externo"] not in fora and chave(l["secao"]) == chave(e["secao"])
                 and abs(float(l["valor"]) + float(e["valor"])) < .005 and str(l["data"]) <= str(e["data"])), key=lambda l: str(l["data"]), default=None)
        if c:
            fora |= {c["id_externo"], e["id_externo"]}
    return fora


def _inicios(linhas: list[dict], hoje: date, desloca: int) -> list[tuple[str, date, bool]]:
    """(mês, primeiro dia, tem recarga), em ordem. A recarga de um mês do calendário vale para o mês `desloca` à frente,
    e o mês do VR vai da primeira recarga dele até a véspera da primeira recarga do mês seguinte."""
    if not linhas:
        return []
    prim: dict[tuple[int, int], date] = {}
    for d in sorted(date.fromisoformat(str(l["data"])[:10]) for l in linhas if l["tipo"] == "recarga"):
        prim.setdefault((d.year, d.month), d)
    nome = lambda am, n: "%04d-%02d" % _mais_meses(*am, n)
    out = [(nome(am, desloca), d, True) for am, d in prim.items()]
    comeco = date.fromisoformat(min(str(l["data"])[:10] for l in linhas))
    if not out:
        return [(nome((hoje.year, hoje.month), 0), comeco, False)]
    if comeco < out[0][1]:   # compras antes da primeira recarga do extrato: pertencem ao mês anterior
        out.insert(0, (nome(next(iter(prim)), desloca - 1), comeco, False))
    return out


def _semanas(ls: list[dict], nomes: list[str], a: date, fim: date, hoje: date, limite: bool,
             separado: dict[str, float], marcadas: set[str]) -> list[dict]:
    """Semanas de segunda a domingo (número ISO) que tocam o mês do VR; `de` e `ate` são os dias dela que são deste mês.

    `pode` = o que restava em cada seção no começo da semana, menos o que está separado (`vr_separado`), dividido
    igualmente pelos dias até a próxima recarga. Compra marcada como a do dinheiro separado fica em `separado`, fora de `secoes`.
    Nas semanas que ainda vão começar, a conta supõe que a semana atual será usada até o limite dela."""
    livres, usadas = [l for l in ls if l["id_externo"] not in marcadas], [l for l in ls if l["id_externo"] in marcadas]
    val = lambda n, x, y, *t: sum(l["valor"] for l in livres if l["secao"] == n and l["tipo"] in t and x.isoformat() <= l["data"] <= y.isoformat())
    out, s, um = [], a - timedelta(days=a.weekday()), timedelta(days=1)
    fixo = {n: separado.get(n, 0.0) - sum(l["valor"] for l in usadas if l["secao"] == n) for n in nomes}   # separado a gastar + separado já gasto
    reserva, corte = {}, a   # depois da semana atual: dinheiro que sobra para as próximas e o dia em que elas começam
    while s <= fim:
        de, ate = max(s, a), min(s + 6 * um, fim)
        saiu = {n: round(0.0 - val(n, de, ate, "compra", "estorno"), 2) for n in nomes}
        pode = None
        if limite:
            dias = (ate - de).days + 1
            tem = reserva if de > hoje else {n: val(n, a, ate, "recarga") + val(n, a, fim, "transferencia") + val(n, a, de - um, "compra", "estorno") - fixo[n] for n in nomes}
            desde = corte if de > hoje else de
            pode = {n: round(max(0.0, tem[n]) * dias / ((fim - desde).days + 1), 2) for n in nomes}
            if de <= hoje <= ate:
                reserva, corte = {n: tem[n] - max(saiu[n], pode[n]) for n in nomes}, ate + um
        fora = round(0.0 - sum(l["valor"] for l in usadas if de.isoformat() <= l["data"] <= ate.isoformat()), 2)
        out.append({"wk": s.isocalendar()[1], "segunda": s.isoformat(), "domingo": (s + 6 * um).isoformat(), "de": de.isoformat(), "ate": ate.isoformat(),
                    "situacao": "futura" if de > hoje else "atual" if hoje <= ate else "passada", "saiu": round(sum(saiu.values()) + fora, 2),
                    "secoes": saiu, "separado": fora,
                    "pode": pode, "pode_total": round(sum(pode.values()), 2) if pode else None})
        s += 7 * um
    return out


def resumo(dados: dict, hoje: date) -> dict:
    """Tudo o que a aba VR mostra. Só lê; nada daqui volta para o cálculo do caixa.

    A conta é uma só: quanto tenho = recarga do mês - saídas do mês, por seção (transferência muda o dinheiro de seção)."""
    ditas = _secoes_ditas(dados)
    linhas = [l | {"data": str(l["data"])[:10], "valor": float(l["valor"])} for l in dados.get("vr_transacao", []) if str(l["data"])[:10] <= hoje.isoformat()]
    nomes = list(dict.fromkeys([*ditas, *(nome_secao(l["secao"], list(ditas)) for l in linhas)]))
    linhas = [l | {"secao": nome_secao(l["secao"], nomes)} for l in linhas]
    fora = _canceladas(linhas)
    vale = [l for l in linhas if l["id_externo"] not in fora]
    mes_dito = _premissas(dados).get("vr_mes_recarga", "")
    ini = _inicios(linhas, hoje, 0 if mes_dito == "mesmo" else 1)
    soma = lambda ls, *tipos: round(sum(l["valor"] for l in ls if l["tipo"] in tipos), 2)
    dia = next((r["recarga_dia"] for r in ditas.values() if r.get("recarga_dia")), None)
    prox, origem = _proxima([a for _, a, r in ini if r], dia, hoje)
    faltam = (prox - hoje).days if prox else None
    regras = [(nome_secao(str(d["alvo"]), nomes), d["valor"]) for d in ler_decisoes(dados.get("decisao", [])) if d.get("tipo") == "vr_separado"]
    marcadas = {str(x) for _, r in regras for x in r.get("compras", [])}
    meses, separados = [], []
    for i, (mes, a, com_recarga) in enumerate(ini):
        b = ini[i + 1][1] - timedelta(days=1) if i + 1 < len(ini) else hoje
        ls = [l for l in vale if a.isoformat() <= l["data"] <= b.isoformat()]
        sec = {}
        for n in nomes:
            x = [l for l in ls if l["secao"] == n]
            r, t, g = soma(x, "recarga"), soma(x, "transferencia"), 0.0 - soma(x, "compra", "estorno")
            sec[n] = {"recarga": r, "transferido": t, "saiu": round(g, 2), "resta": round(r + t - g, 2) if com_recarga else None}
        fim = max(b, prox - timedelta(days=1)) if prox and com_recarga and i + 1 == len(ini) else b
        corrente = com_recarga and i + 1 == len(ini)
        falta = {n: 0.0 for n in nomes}   # separado do mês em andamento que ainda não foi gasto
        for n, r in regras if corrente else []:
            v, ids = float(r.get("valor") or 0), {str(x) for x in r.get("compras", [])}
            gasto = round(0.0 - sum(l["valor"] for l in ls if l["id_externo"] in ids), 2)
            separados.append({"secao": n, "valor": v, "para": str(r.get("para", "")), "gasto": gasto, "falta": round(max(0.0, v - gasto), 2)})
            falta[n] = falta.get(n, 0.0) + separados[-1]["falta"]
        semanas = _semanas(ls, nomes, a, fim, hoje, corrente and fim > b, falta, marcadas)
        ent, sai = round(sum(v["recarga"] for v in sec.values()), 2), round(sum(v["saiu"] for v in sec.values()), 2)
        meses.append({"mes": mes, "de": a.isoformat(), "ate": b.isoformat(), "recarga": ent, "saiu": sai, "resta": round(ent - sai, 2) if com_recarga else None,
                      "situacao": "em andamento" if i + 1 == len(ini) else "completo" if com_recarga else "parcial", "secoes": sec, "semanas": semanas})
    pend, avisos = [], _transferencias_soltas(linhas)
    if meses:
        for n in dict.fromkeys(s["secao"] for s in separados):
            quer, tem = sum(s["falta"] for s in separados if s["secao"] == n), meses[-1]["secoes"].get(n, {}).get("resta") or 0.0
            if quer > tem + .004:
                avisos.append(f"{n}: há {quer:.2f} separados, mas restam {tem:.2f}. Diga de qual caixinha sai a diferença".replace(".", ",", 2))
    secoes = []
    for n in nomes:
        r, ls = ditas.get(n, {}), [l for l in linhas if l["secao"] == n]
        secoes.append({"nome": n, "uso": r.get("uso", ""), "estrategia": r.get("estrategia", ""), "tem_extrato": bool(ls),
                       "ultima_recarga": next((m["secoes"][n]["recarga"] for m in reversed(meses) if m["secoes"][n]["recarga"]), None)})
        if not r.get("uso"):
            pend.append(f"{n}: diga onde ela pode ser usada e para que você quer usá-la")
        elif not r.get("estrategia"):
            pend.append(f"{n}: diga para que você quer usá-la")
        if not ls:
            pend.append(f"{n}: ainda sem extrato importado")
    importado = max((str(l.get("visto_primeira_vez") or "")[:10] for l in linhas), default="")
    if importado and (hoje - date.fromisoformat(importado)).days > DIAS_EXTRATO_VELHO:
        avisos.append(f"Os últimos lançamentos novos entraram em {importado[8:10]}/{importado[5:7]}: baixe um extrato novo no app e envie")
    est = [d["valor"].get("texto", "") for d in ler_decisoes(dados.get("decisao", [])) if d.get("tipo") == "vr_estrategia"]
    mov = sorted(linhas, key=lambda l: (l["data"], l["secao"]), reverse=True)
    return {"hoje": hoje.isoformat(), "usa": usa_vr(dados), "extracao": "manual", "importado_em": importado,
            "periodo": [mov[-1]["data"], mov[0]["data"]] if mov else [], "estrategia": " ".join(e for e in est if e),
            "mes_da_recarga": "mesmo" if mes_dito == "mesmo" else "seguinte", "mes_da_recarga_dito": mes_dito in ("mesmo", "seguinte"),
            "secoes": secoes, "meses": meses, "separados": separados,
            "proxima_recarga": prox.isoformat() if prox else "", "proxima_origem": origem, "dias_ate_recarga": faltam,
            "movimentos": [{"data": l["data"], "secao": l["secao"], "descricao": l["descricao"], "tipo": l["tipo"], "valor": round(l["valor"], 2)} for l in mov],
            "pendencias": pend, "avisos": avisos, "entra_no_caixa": False}
