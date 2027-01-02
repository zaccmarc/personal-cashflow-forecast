"""Comando `extrair`: lê o AUVP (só leitura), normaliza e devolve as linhas NOVAS para o Claude gravar na planilha.

A planilha continua a fonte da verdade: este módulo compara com o que já está nela (arquivos em --dados)
e entrega só o que falta, sem duplicar. O bruto completo fica em <dados>/bruto/ (local, fora do repositório).
"""
from __future__ import annotations
import hashlib, json
from datetime import date, timedelta
from pathlib import Path
from .auvp import ClienteAUVP
from .pipeline import de_matriz, extrair_bruto, normalizar, para_celulas
from .servico import carregar_dir

CHAVE = {"transacao": "id_externo", "conta": "id_externo", "categoria": "id_externo", "caixinha": "id_externo",
         "fatura": "id_externo"}
SEMPRE = ("saldo_snapshot", "raw_extracao")   # uma linha nova a cada extração


MUDAM = ("data", "descricao", "valor", "interna", "ignorada", "categoria_id", "caixinha_id", "tags")


def _igual(a, b) -> bool:
    try:
        return abs(float(a) - float(b)) < 0.005
    except (TypeError, ValueError):
        return str(a or "").strip() == str(b or "").strip()


def alteradas(pasta: str, linhas: list[dict]) -> list[dict]:
    """Transações que já estão na planilha, mas mudaram na fonte (ex.: ganharam caixinha depois). Compara com a aba crua, sem as
    decisões do usuário, e devolve a linha da planilha com as células novas (mantém `visto_primeira_vez`)."""
    arq = Path(pasta, "transacao.json")
    if not arq.exists():
        return []
    m = json.loads(arq.read_text())
    m = m["values"] if isinstance(m, dict) else m
    antes = {str(l["id_externo"]): (i + 2, l) for i, l in enumerate(de_matriz("transacao", m) if m else [])}
    out = []
    for l in linhas:
        n, v = antes.get(str(l["id_externo"]), (0, None))
        if v:
            campos = [k for k in MUDAM if not _igual(v.get(k, ""), l.get(k, ""))]
            if campos:
                nova = {**l, "visto_primeira_vez": v.get("visto_primeira_vez", "")}
                out.append({"linha": n, "id_externo": str(l["id_externo"]), "mudou": campos,
                            "celulas": para_celulas("transacao", [nova])[0]})
    return out


def extrair(pasta: str, meses: int, hoje: date, cliente=None, fonte: str = "auvp", itens: list[str] | None = None) -> dict:
    existente = carregar_dir(pasta)
    ano, mes0 = divmod(hoje.year * 12 + hoje.month - 1 - meses, 12)   # vale também para mais de 12 meses
    de = date(ano, mes0 + 1, 1)
    if fonte == "pluggy":
        from datetime import datetime, timezone
        from .fontes.pluggy import ClientePluggy, ler_pluggy, normalizar_pluggy
        if not itens:
            return {"erro": "informe --item <itemId do Meu Pluggy> (e PLUGGY_CLIENT_ID/PLUGGY_CLIENT_SECRET no ambiente)"}
        bruto = ler_pluggy(cliente or ClientePluggy(), itens, de, hoje + timedelta(days=90))
        bruto["_ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        norm = normalizar_pluggy(bruto, bruto["_ts"])
        h = hashlib.sha256(json.dumps(bruto, sort_keys=True, default=str).encode()).hexdigest()[:16]
        log = [{"id": f"{bruto['_ts']}|pluggy", "fonte": "pluggy", "ferramenta": "contas+v2/transacoes",
                "parametros_json": json.dumps({"de": str(de), "itens": len(itens)}), "extraido_em": bruto["_ts"], "hash": h}]
    elif fonte == "auvp":
        cliente = cliente or ClienteAUVP()
        bruto, log = extrair_bruto(cliente, de, hoje + timedelta(days=90))
        norm = normalizar(bruto)
        # uma linha por extração (o detalhe por chamada fica no bruto local)
        log = [{"id": f"{bruto['_ts']}|auvp", "fonte": "auvp", "ferramenta": "+".join(dict.fromkeys(l["ferramenta"] for l in log)),
                "parametros_json": json.dumps({"de": str(de), "ate": str(hoje + timedelta(days=90)), "chamadas": len(log)}),
                "extraido_em": bruto["_ts"], "hash": hashlib.sha256("".join(l["hash"] for l in log).encode()).hexdigest()[:16]}]
    else:
        return {"erro": "fontes que extraem: auvp, pluggy. Sem fonte automática, preencha as abas à mão (veja onboarding --fonte manual)."}
    norm["raw_extracao"] = log
    Path(pasta, "bruto").mkdir(parents=True, exist_ok=True)
    Path(pasta, "bruto", f"{bruto['_ts'][:10]}.json").write_text(json.dumps(bruto, ensure_ascii=False, default=str))
    resumo, anexar = {}, {}
    for aba, linhas in norm.items():
        if aba in SEMPRE:
            novas = linhas
        else:
            ja = {str(l[CHAVE[aba]]) for l in existente.get(aba, [])}
            novas = [l for l in linhas if str(l[CHAVE[aba]]) not in ja]
        anexar[aba] = para_celulas(aba, novas)
        resumo[aba] = {"lidas": len(linhas), "novas": len(novas), "ja_na_planilha": len(existente.get(aba, [])),
                       "proxima_linha": len(existente.get(aba, [])) + 2}
    Path(pasta, "novas.json").write_text(json.dumps(anexar, ensure_ascii=False))
    alt = alteradas(pasta, norm["transacao"])
    vistas, ate = {str(l["id_externo"]) for l in norm["transacao"]}, (hoje + timedelta(days=90)).isoformat()
    sumiram = [{k: t.get(k) for k in ("id_externo", "data", "descricao", "valor")} for t in existente.get("transacao", [])
               if t.get("fonte") == fonte and de.isoformat() <= str(t["data"])[:10] <= ate and str(t["id_externo"]) not in vistas]
    Path(pasta, "alteradas.json").write_text(json.dumps(alt, ensure_ascii=False))
    return {"janela": [de.isoformat(), (hoje + timedelta(days=90)).isoformat()], "resumo": resumo,
            "transacoes_alteradas": {"quantas": len(alt), "em": str(Path(pasta, "alteradas.json")),
                                     "como_gravar": "regravar cada `celulas` na `linha` indicada da aba transacao"},
            "sumiram_da_fonte": sumiram,   # estão na planilha, mas a fonte não traz mais: podem ser compra pendente que mudou de id
            "novas_linhas_em": str(Path(pasta, "novas.json")),
            "como_gravar": "para cada aba com novas > 0, acrescentar as linhas de novas.json[aba] a partir de proxima_linha, "
                           "sem cabeçalho; depois reler a aba e conferir a contagem"}
