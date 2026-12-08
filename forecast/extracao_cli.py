"""Comando `extrair`: lê o AUVP (só leitura), normaliza e devolve as linhas NOVAS para o Claude gravar na planilha.

A planilha continua a fonte da verdade: este módulo compara com o que já está nela (arquivos em --dados)
e entrega só o que falta, sem duplicar. O bruto completo fica em <dados>/bruto/ (local, fora do repositório).
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from pathlib import Path
from .auvp import ClienteAUVP
from .pipeline import extrair_bruto, normalizar, para_celulas
from .servico import carregar_dir

CHAVE = {"transacao": "id_externo", "conta": "id_externo", "categoria": "id_externo", "caixinha": "id_externo",
         "fatura": "id_externo"}
SEMPRE = ("saldo_snapshot", "raw_extracao")   # uma linha nova a cada extração


def extrair(pasta: str, meses: int, hoje: date, cliente=None, fonte: str = "auvp", itens: list[str] | None = None) -> dict:
    existente = carregar_dir(pasta)
    de = date(hoje.year - (hoje.month <= meses), (hoje.month - meses - 1) % 12 + 1, 1)
    if fonte == "pluggy":
        import hashlib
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
    return {"janela": [de.isoformat(), (hoje + timedelta(days=90)).isoformat()], "resumo": resumo,
            "novas_linhas_em": str(Path(pasta, "novas.json")),
            "como_gravar": "para cada aba com novas > 0, acrescentar as linhas de novas.json[aba] a partir de proxima_linha, "
                           "sem cabeçalho; depois reler a aba e conferir a contagem"}
