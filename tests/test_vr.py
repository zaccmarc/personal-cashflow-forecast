"""VR: extração manual, regras do usuário, fora do caixa. Só dados fictícios."""
import json, re
from datetime import date
import pytest
from forecast import vr
from forecast.dashboard import gerar
from forecast.servico import calcular
from forecast.tools import main
from tests.fixtures import dados_ficticios, gravar

HOJE = date(2026, 12, 5)
TOPO = "Extrato do período\n 01 DE OUTUBRO DE 2026 a {ate} DE 2026\nDados do cliente\nConta:  000001\nMovimentações\n"
REFEICAO = TOPO.format(ate="05 DE DEZEMBRO") + """
01 OUT 2026
    Debito A Vista                     R$ 50,00
27 OUT 2026
    Recarga Benefício Refeição      R$ 1.000,00
    Debito A Vista                     R$ 20,00
    Debito A Vista                     R$ 20,00
02 NOV 2026
    Transferencia Debito              R$ 100,00
26 NOV 2026
    Recarga Benefício Refeição      R$ 1.000,00
\f28 NOV 2026
    Debito A Vista                    R$ 300,00
Não nos responsabilizamos pelo uso indevido.
"""
MERCADO = TOPO.format(ate="05 DE DEZEMBRO") + """
02 NOV 2026
    Transferencia Credito             R$ 100,00
03 NOV 2026
    Debito A Vista                     R$ 60,00
    Debito A Vista | Cancelamento Transação - Crédito   R$ 60,00
"""


def _regra(secao, **v):
    return {"id": secao, "tipo": "vr_secao", "alvo": secao, "valor_json": json.dumps(v), "ativa": "SIM"}


def _importa(tmp_path, dados, hoje="2026-12-05", **textos):
    gravar(dados, tmp_path)
    args = []
    for s, t in textos.items():
        (tmp_path / f"{s}.txt").write_text(t)
        args += ["--extrato", f"{s}={tmp_path / s}.txt"]
    return main(["vr-importar", "--dados", str(tmp_path), "--hoje", hoje, *args])


def _com_vr(tmp_path, *decisoes, **textos):
    d = dados_ficticios()
    d["decisao"] += decisoes
    r = _importa(tmp_path, d, **(textos or {"refeicao": REFEICAO, "alimentacao": MERCADO}))
    from forecast.pipeline import ABAS_USUARIO, de_matriz
    d["vr_transacao"] = de_matriz("vr_transacao", [ABAS_USUARIO["vr_transacao"], *r["acrescentar_linhas"]])
    return d, r


def test_le_o_extrato_com_sinais_e_compras_repetidas():
    e = vr.ler_extrato(REFEICAO, "Refeição")
    assert (e["de"], e["ate"], len(e["linhas"])) == ("2026-10-01", "2026-12-05", 7)
    assert sum(l["valor"] for l in e["linhas"]) == 1510.0
    iguais = [l for l in e["linhas"] if l["valor"] == -20]
    assert len({l["id_externo"] for l in iguais}) == 2
    assert [l["tipo"] for l in vr.ler_extrato(MERCADO, "Alimentação")["linhas"]] == ["transferencia", "compra", "estorno"]


def test_lancamento_desconhecido_para_tudo():
    with pytest.raises(RuntimeError, match="não sei ler"):
        vr.ler_extrato(REFEICAO + "29 NOV 2026\n   Tarifa Nova     R$ 5,00\n", "Refeição")
    with pytest.raises(RuntimeError, match="não parece"):
        vr.ler_extrato("outro documento R$ 5,00", "Refeição")


def test_arquivo_de_outra_secao_e_recusado():
    with pytest.raises(RuntimeError, match="recarga deste extrato é de Refeição"):
        vr.ler_extrato(REFEICAO, "Multi")
    assert vr.ler_extrato(REFEICAO, "Vale da empresa")["linhas"]   # nome próprio do usuário: não há como conferir


def test_reimportar_nao_duplica_e_periodo_sobreposto_so_traz_o_novo(tmp_path):
    d, r = _com_vr(tmp_path)
    assert [x["novas"] for x in r["extratos"]] == [7, 3] and r["avisos"] == []
    de_novo = _importa(tmp_path, d, refeicao=REFEICAO + "04 DEZ 2026\n  Debito A Vista   R$ 9,00\n")
    assert [x["novas"] for x in de_novo["extratos"]] == [1] and de_novo["proxima_linha"] == 12
    menos = _importa(tmp_path, d, refeicao=REFEICAO.replace("    Debito A Vista                    R$ 300,00\n", ""))
    assert [x["valor"] for x in menos["sumiram_do_extrato"]] == [-300.0]


def test_transferencia_de_um_lado_so_avisa_que_falta_extrato(tmp_path):
    _, r = _com_vr(tmp_path, refeicao=REFEICAO)
    assert len(r["avisos"]) == 1 and "02/11" in r["avisos"][0]


def test_vr_nunca_entra_no_caixa(tmp_path):
    d, _ = _com_vr(tmp_path, _regra("Refeição", uso="restaurantes", recarga_valor=1000))
    antes, depois = calcular(dados_ficticios(), HOJE), calcular(d, HOJE)
    assert json.dumps(antes, default=str) == json.dumps(depois, default=str)


def test_onboarding_pergunta_e_quem_nao_tem_vr_nao_ve_a_aba(tmp_path):
    from forecast.onboarding import pendencias
    ids = lambda d: [p["id"] for p in pendencias(d, HOJE) if p["id"].startswith("vr")]
    d = dados_ficticios()
    assert ids(d) == ["vr"] and vr.resumo(d, HOJE)["usa"] is None
    d["premissa"].append({"chave": "vr_usa", "valor": "nao"})
    assert ids(d) == [] and vr.resumo(d, HOJE)["usa"] is False
    d, _ = _com_vr(tmp_path)
    assert ids(d) == ["vr_secoes", "vr_mes", "vr_estrategia"]


def test_dashboard_leva_a_aba_vr_com_o_aviso_de_extracao_manual(tmp_path):
    html = gerar(_com_vr(tmp_path)[0], HOJE)
    dados = json.loads(re.search(r"const RAW=(\{.*?\});const FT=", html, re.S).group(1))
    assert 'data-tab="vr"' in html and "a extração é manual" in html
    assert dados["vr"]["entra_no_caixa"] is False and len(dados["vr"]["movimentos"]) == 10


MULTI = TOPO.format(ate="05 DE DEZEMBRO") + """
26 NOV 2026
    Recarga Multi                   R$ 500,00
    Debito A Vista                     R$ 45,00
    Debito A Vista                     R$ 10,00
27 NOV 2026
    Debito A Vista                     R$ 30,00
30 NOV 2026
    Debito A Vista                     R$ 20,00
01 DEZ 2026
    Debito A Vista                    R$ 10,00
"""


REGRAS = [_regra(n, uso="x", estrategia="y") for n in ("Refeição", "Alimentação", "Multi")]


def _tres(tmp_path):
    return _com_vr(tmp_path, *REGRAS, refeicao=REFEICAO, alimentacao=MERCADO, multi=MULTI)[0]


def test_mes_e_o_seguinte_ao_da_recarga_e_resta_e_recarga_menos_saidas(tmp_path):
    r = vr.resumo(_tres(tmp_path), HOJE)
    assert [(m["mes"], m["de"], m["ate"], m["situacao"]) for m in r["meses"]] == [
        ("2026-10", "2026-10-01", "2026-10-26", "parcial"), ("2026-11", "2026-10-27", "2026-11-25", "completo"),
        ("2026-12", "2026-11-26", "2026-12-05", "em andamento")]
    out, nov, dez = r["meses"]
    assert (out["saiu"], out["resta"]) == (50.0, None)   # a recarga de outubro não está no extrato
    assert nov["secoes"]["Refeição"] == {"recarga": 1000.0, "transferido": -100.0, "saiu": 40.0, "resta": 860.0}
    assert nov["secoes"]["Alimentação"] == {"recarga": 0, "transferido": 100.0, "saiu": 0.0, "resta": 100.0}   # compra cancelada se anula
    assert nov["resta"] == 960.0   # transferência não muda o total
    assert (dez["recarga"], dez["saiu"], dez["resta"]) == (1500.0, 415.0, 1085.0)
    assert (r["proxima_recarga"], r["dias_ate_recarga"]) == ("2026-12-26", 21)
    assert r["pendencias"] == [] and r["avisos"] == []


def test_semanas_somam_o_mes_e_quebram_na_recarga(tmp_path):
    for m in vr.resumo(_tres(tmp_path), HOJE)["meses"]:
        assert round(sum(w["saiu"] for w in m["semanas"]), 2) == m["saiu"]
        fim = "2026-12-25" if m["situacao"] == "em andamento" else m["ate"]   # o mês em andamento vai até a véspera da próxima recarga
        assert (m["semanas"][0]["de"], m["semanas"][-1]["ate"]) == (m["de"], fim)
        assert (m["semanas"][0]["pode"] is None) == (m["situacao"] != "em andamento")
        assert all(date.fromisoformat(w["de"]).weekday() == 0 for w in m["semanas"][1:])


def test_recarga_extra_no_mesmo_mes_soma(tmp_path):
    d = _tres(tmp_path)
    antes = vr.resumo(d, HOJE)["meses"]
    d["vr_transacao"].append({"id_externo": "extra", "secao": "Multi", "data": "2026-11-28", "descricao": "Recarga Multi", "valor": 200.0,
                              "tipo": "recarga", "visto_primeira_vez": "2026-12-05"})
    m = vr.resumo(d, HOJE)["meses"]
    assert m[:-1] == antes[:-1] and (m[-1]["secoes"]["Multi"]["recarga"], m[-1]["resta"]) == (700.0, 1285.0)


def test_recarga_no_mesmo_mes_se_o_usuario_disser(tmp_path):
    d = _tres(tmp_path)
    d["premissa"].append({"chave": "vr_mes_recarga", "valor": "mesmo"})
    r = vr.resumo(d, HOJE)
    assert [m["mes"] for m in r["meses"]] == ["2026-09", "2026-10", "2026-11"] and r["mes_da_recarga_dito"]
    d["vr_transacao"] = [l for l in d["vr_transacao"] if l["tipo"] != "recarga"]
    r = vr.resumo(d, HOJE)
    assert [(m["mes"], m["resta"]) for m in r["meses"]] == [("2026-12", None)]


def test_limite_da_semana_fecha_com_a_recarga(tmp_path):
    m = vr.resumo(_tres(tmp_path), HOJE)["meses"][-1]
    w = m["semanas"]
    assert [(x["wk"], x["segunda"], x["domingo"], x["situacao"]) for x in w] == [
        (48, "2026-11-23", "2026-11-29", "passada"), (49, "2026-11-30", "2026-12-06", "atual"), (50, "2026-12-07", "2026-12-13", "futura"),
        (51, "2026-12-14", "2026-12-20", "futura"), (52, "2026-12-21", "2026-12-27", "futura")]
    assert w[0]["pode"]["Multi"] == round(500 * 4 / 30, 2)            # 4 dos 30 dias do mês
    assert w[1]["pode"]["Multi"] == round((500 - 85) * 7 / 26, 2)     # o que restava na segunda, pelos 26 dias que faltavam
    for n in ("Refeição", "Multi"):   # gasto até hoje + o que ainda cabe nesta semana + as próximas = recarga
        total = w[0]["secoes"][n] + max(w[1]["secoes"][n], w[1]["pode"][n]) + sum(x["pode"][n] for x in w[2:])
        assert abs(total - m["secoes"][n]["recarga"]) < .03
    d = _tres(tmp_path)
    d["vr_transacao"].append({"id_externo": "g", "secao": "Multi", "data": "2026-12-05", "descricao": "x", "valor": -900.0, "tipo": "compra", "visto_primeira_vez": ""})
    assert [x["pode"]["Multi"] for x in vr.resumo(d, HOJE)["meses"][-1]["semanas"][2:]] == [0.0, 0.0, 0.0]   # passou da recarga: nada a gastar


def test_dinheiro_separado_sai_do_limite(tmp_path):
    d = _tres(tmp_path)
    antes = vr.resumo(d, HOJE)["meses"][-1]
    sep = lambda **v: d["decisao"].append({"id": "s", "tipo": "vr_separado", "alvo": "Multi", "valor_json": json.dumps(v), "ativa": "SIM"})
    sep(valor=130, para="mercado")
    r = vr.resumo(d, HOJE)
    m = r["meses"][-1]
    assert r["separados"] == [{"secao": "Multi", "valor": 130.0, "para": "mercado", "gasto": 0.0, "falta": 130.0}]
    assert m["semanas"][1]["pode"]["Multi"] == round((500 - 85 - 130) * 7 / 26, 2)
    assert m["semanas"][1]["pode"]["Refeição"] == antes["semanas"][1]["pode"]["Refeição"] and m["resta"] == antes["resta"]
    # a compra aconteceu e o usuário disse qual foi: o limite não muda e ela não conta como gasto da semana
    d["vr_transacao"].append({"id_externo": "merc", "secao": "Multi", "data": "2026-12-05", "descricao": "x", "valor": -130.0, "tipo": "compra", "visto_primeira_vez": ""})
    d["decisao"].pop(); sep(valor=130, para="mercado", compras=["merc"])
    n = vr.resumo(d, HOJE)["meses"][-1]
    assert [w["pode"] for w in n["semanas"]] == [w["pode"] for w in m["semanas"]]
    assert (n["semanas"][1]["secoes"], n["semanas"][1]["separado"]) == (m["semanas"][1]["secoes"], 130.0)
    assert round(sum(w["saiu"] for w in n["semanas"]), 2) == n["saiu"]
    d["decisao"].pop(); sep(valor=9000)
    assert any("separados" in a for a in vr.resumo(d, HOJE)["avisos"])
