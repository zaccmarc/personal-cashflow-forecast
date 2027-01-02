"""Ferramentas finas para o Claude chamar. Cada comando lê JSON de uma pasta e escreve JSON na saída.

python3 -m forecast.tools <comando> --dados PASTA [--hoje AAAA-MM-DD] [--conta X] [--categoria X] [--caixinha X] [--tag X]

Comandos: posso-gastar, saldo, proximos, cenario, registrar-previsao, avaliar, extrair, dashboard, calculadora, modelo-planilha, comparar-fontes (lê o Meu Pluggy só para leitura e compara com a aba transacao; --item ID), onboarding (pendências de configuração; --fonte pluggy; --parcelas DESC:VALOR:DATA:N; --modelo 50-30-20|6-potes devolve as linhas sugeridas, sem gravar).
dashboard e calculadora escrevem um HTML em --saida (dados reais: nunca commitar nem publicar fora de artifact privado).
compras (lista, baixas pelo extrato e dúvidas), compra-nova (--compra) e orcamento-mensal devolvem células para gravar na planilha.
meses: cada mês fechado, real e planejado (o que entrou, gastos, metas, com quanto termina), a estratégia e a recomendação; a mesma conta da aba Compras.
vr (resumo da aba VR) e vr-importar (--extrato SECAO=ARQUIVO.pdf, um por seção): cartão de benefício, extração manual; fora do caixa.
testar-previsao: quanto cada método de gasto variável teria errado (WAPE) em meses que ele não viu; --historico PASTA soma uma extração mais longa.
Os filtros podem repetir e aceitam id ou nome. Nenhum comando grava na planilha nem no AUVP.
"""
from __future__ import annotations
import argparse, json, sys
from datetime import date
from pathlib import Path
from .modelos import Compromisso
from .previsao import linhas_previsao, avaliar
from .servico import carregar_dir, calcular, montar_filtro


def _args(argv):
    p = argparse.ArgumentParser(prog="forecast.tools")
    p.add_argument("comando", choices=["posso-gastar", "saldo", "proximos", "cenario", "registrar-previsao", "avaliar",
                                       "extrair", "dashboard", "calculadora", "modelo-planilha", "onboarding", "comparar-fontes",
                                       "compras", "compra-nova", "orcamento-mensal", "meses", "vr", "vr-importar", "testar-previsao"])
    p.add_argument("--dados", default=".")
    p.add_argument("--hoje")
    for f in ("conta", "categoria", "caixinha", "tag"):
        p.add_argument(f"--{f}", action="append", default=[])
    p.add_argument("--evento", action="append", default=[], help="DATA:VALOR:DESCRICAO (valor negativo = saída)")
    p.add_argument("--pagar", type=float, help="atalho de cenário: saída de R$ X (use com --dia)")
    p.add_argument("--dia")
    p.add_argument("--serie", action="store_true")
    p.add_argument("--modelo", help="onboarding: modelo de caixinhas (50-30-20 ou 6-potes)")
    p.add_argument("--parcelas", action="append", default=[], help="onboarding: DESCRICAO:VALOR:PRIMEIRA_DATA:N[:JA_PAGAS]")
    p.add_argument("--caixinha-transacao", action="append", default=[], help="onboarding: ID_DA_TRANSACAO:CAIXINHA")
    p.add_argument("--fonte", help="extrair: auvp (padrão) ou pluggy; onboarding: guia de conexão de uma fonte (auvp, pluggy, manual)")
    p.add_argument("--item", action="append", default=[], help="comparar-fontes e extrair --fonte pluggy: itemId do Meu Pluggy (repetir)")
    p.add_argument("--meses-comparar", type=int, default=6)
    p.add_argument("--saida", help="dashboard e calculadora: arquivo HTML de saída")
    p.add_argument("--compra", action="append", default=[], help="compra-nova: NOME:VALOR:CAIXINHA[:FORMA[:PARCELAS[:DATA]]]")
    p.add_argument("--extrato", action="append", default=[], help="vr-importar: SECAO=ARQUIVO.pdf (repetir, um por seção)")
    p.add_argument("--historico", help="testar-previsao: pasta de um `extrair --meses 24` com mais histórico que a planilha")
    p.add_argument("--meses", type=int, default=6, help="extrair: meses de histórico")
    return p.parse_args(argv)


def _eventos(a) -> list[Compromisso]:
    ev = []
    for e in a.evento:
        d, v, *desc = e.split(":", 2)
        ev.append(Compromisso(date.fromisoformat(d), (desc[0] if desc else "cenário"), float(v), "cenario"))
    if a.pagar is not None:
        ev.append(Compromisso(date.fromisoformat(a.dia), "cenário: pagamento", -abs(a.pagar), "cenario"))
    return ev


def main(argv: list[str]) -> dict:
    try:
        return _main(argv)
    except (RuntimeError, PermissionError) as e:   # credencial ausente, fonte fora do ar: mensagem clara, sem traceback
        return {"erro": str(e)}


SEM_SALDO = {"erro": "A planilha não tem saldo das contas (aba saldo_snapshot vazia), então não há de onde partir. "
                     "Rode `extrair` (AUVP ou Pluggy) ou preencha conta, saldo_snapshot e transacao à mão (`onboarding --fonte manual`)."}


def _main(argv: list[str]) -> dict:
    a = _args(argv)
    if a.comando == "modelo-planilha":
        from .pipeline import ABAS, ABAS_USUARIO, ABAS_CALCULADAS
        from .decisoes import PADRAO
        return {"abas": ABAS | ABAS_USUARIO | ABAS_CALCULADAS, "premissas_padrao": PADRAO,
                "instrucao": "crie uma aba por chave com o cabeçalho na linha 1; a aba premissa só precisa das chaves que mudam o padrão"}
    if a.comando == "extrair":
        from .extracao_cli import extrair
        return extrair(a.dados, a.meses, date.fromisoformat(a.hoje) if a.hoje else date.today(),
                       fonte=a.fonte or "auvp", itens=a.item)
    dados = carregar_dir(a.dados)
    hoje = date.fromisoformat(a.hoje) if a.hoje else date.today()
    if a.comando == "comparar-fontes":
        from .fontes.pluggy import ClientePluggy, normalizar_transacao, comparar
        if not a.item:
            return {"erro": "informe --item <itemId do Meu Pluggy> (e PLUGGY_CLIENT_ID/PLUGGY_CLIENT_SECRET no ambiente)"}
        de = date(hoje.year - (hoje.month <= a.meses_comparar), (hoje.month - a.meses_comparar - 1) % 12 + 1, 1)
        c, brutas = ClientePluggy(), []
        for item in a.item:
            for conta in c.contas(item):
                brutas += c.transacoes(conta["id"], de, hoje)
        r = comparar([normalizar_transacao(t) for t in brutas], dados["transacao"], de.isoformat(), hoje.isoformat())
        return r | {"nada_foi_gravado": True}
    if a.comando == "onboarding":
        from .onboarding import pendencias, linhas_modelo, MODELOS
        if a.fonte:
            from .onboarding import guia_fonte, GUIAS_FONTE
            return guia_fonte(a.fonte) if a.fonte in GUIAS_FONTE else {"erro": f"fontes: {', '.join(GUIAS_FONTE)}"}
        if a.caixinha_transacao:
            from .onboarding import linhas_caixinha_transacao
            ls = [linhas_caixinha_transacao(*x.split(":", 1))["decisao"][0] for x in a.caixinha_transacao if ":" in x]
            return {"decisao": ls, "nada_foi_gravado": True} if ls else {"erro": "use ID_DA_TRANSACAO:CAIXINHA"}
        if a.parcelas:
            from .onboarding import linhas_parcelas
            try:
                ls = [linhas_parcelas(x[0], float(x[1]), x[2], int(x[3]), int(x[4]) if len(x) > 4 else 0)["decisao"]
                      for x in (q.split(":") for q in a.parcelas)]
            except (ValueError, IndexError):
                return {"erro": "use DESCRICAO:VALOR:PRIMEIRA_DATA(AAAA-MM-DD):N[:JA_PAGAS]"}
            return {"decisao": [l for g in ls for l in g], "nada_foi_gravado": True}
        if a.modelo:
            return linhas_modelo(a.modelo) if a.modelo in MODELOS else {"erro": f"modelos: {', '.join(MODELOS)}"}
        return {"pendencias": pendencias(dados, hoje), "nada_foi_gravado": True}
    if a.comando == "compras":
        from .compras import baixas, ler_compras
        return {"compras": [{k: v for k, v in c.items() if k != "descartadas"} for c in ler_compras(dados["compra"])],
                **baixas(dados, hoje), "nada_foi_gravado": True}
    if a.comando == "compra-nova":
        from .compras import nova_compra, celulas_compra
        novas = []
        try:
            for x in a.compra:
                novas.append(nova_compra(x, {**dados, "compra": dados["compra"] + novas}, hoje))
        except ValueError as e:
            return {"erro": str(e)}
        if not novas:
            return {"erro": "informe --compra NOME:VALOR:CAIXINHA[:FORMA[:PARCELAS[:DATA]]]"}
        return {"aba": "compra", "proxima_linha": len(dados["compra"]) + 2, "acrescentar_linhas": celulas_compra(novas),
                "nada_foi_gravado": True}
    if a.comando == "testar-previsao":
        from .backtest import com_historico, testar
        if a.historico and not Path(a.historico, "novas.json").exists():
            return {"erro": f"não achei {a.historico}/novas.json: rode antes `extrair --dados {a.historico} --meses 24`"}
        return testar(com_historico(dados, a.historico) if a.historico else dados, hoje)
    if a.comando in ("vr", "vr-importar"):
        from . import vr
        if a.comando == "vr-importar":
            return vr.importar(dados, a.extrato, hoje.isoformat())
        return vr.resumo(dados, hoje)
    if not dados.get("saldo_snapshot"):
        return SEM_SALDO
    filtro = montar_filtro(dados, a.conta, a.categoria, a.caixinha, a.tag)
    if a.comando in ("dashboard", "calculadora"):
        if not a.saida:
            return {"erro": "informe --saida arquivo.html"}
        from .dashboard import gerar, gerar_calculadora
        html = (gerar if a.comando == "dashboard" else gerar_calculadora)(dados, hoje, filtro)
        Path(a.saida).write_text(html)
        return {"arquivo": a.saida, "bytes": len(html.encode()), "publicar": "só como artifact privado"}
    if a.comando == "orcamento-mensal":
        from .compras import orcamento_mensal, celulas_orcamento
        ls = orcamento_mensal(dados, hoje, calcular(dados, hoje)["eventos"], meses=36)   # todo mês completo que a planilha tiver
        return {"aba": "orcamento_mensal", "regravar_a_partir_da_linha": 2, "linhas": celulas_orcamento(ls), "nada_foi_gravado": True}
    if a.comando == "meses":
        from .meses import resumo
        return resumo(dados, hoje)
    if a.comando == "avaliar":
        return avaliar(dados, hoje)
    if a.comando == "cenario":
        antes = calcular(dados, hoje, filtro)
        depois = calcular(dados, hoje, filtro, _eventos(a), serie=a.serie)
        if antes["recorte_de_gasto"]:
            return {"erro": "cenário só vale para o caixa (sem filtro de caixinha, categoria ou tag)"}
        pg = lambda r: {"teto_dia": r["teto_sem_gasto_variavel"]["por_dia"],
                        **{m: v["por_dia"] for m, v in r["posso_gastar_alem_do_habitual"].items()}}
        return {"simulacao": "não grava nada", "eventos": [vars(e) | {"data": e.data.isoformat()} for e in _eventos(a)],
                "antes": {"saldo_final": antes["saldo_final"], "menor_saldo": antes["menor_saldo"], "posso_gastar_dia": pg(antes)},
                "depois": {"saldo_final": depois["saldo_final"], "menor_saldo": depois["menor_saldo"], "posso_gastar_dia": pg(depois),
                           "semanas": depois["semanas"]},
                "avisos": depois["avisos"], "definicoes_usadas": depois["definicoes_usadas"]}
    r = calcular(dados, hoje, filtro, serie=a.comando == "registrar-previsao" or a.serie)
    if a.comando == "registrar-previsao":
        if r["recorte_de_gasto"]:
            return {"erro": "previsão de saldo só vale para o caixa (sem filtro de caixinha, categoria ou tag)"}
        return {"aba": "previsao", "acrescentar_linhas": linhas_previsao(r)}
    if a.comando == "proximos":
        return {k: r[k] for k in ("hoje", "fim", "eventos", "avisos") if k in r} | (
            {"comprometido_no_recorte": r["comprometido_no_recorte"]} if r["recorte_de_gasto"] else {})
    if a.comando == "saldo":
        return {k: r[k] for k in ("hoje", "fim", "saldo_caixa", "saldo_final", "menor_saldo", "semanas", "serie", "avisos",
                                  "definicoes_usadas") if k in r}
    return r   # posso-gastar: resposta completa


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), ensure_ascii=False, indent=1, default=str))
