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


def test_resumo_ciclos_saldo_minimo_e_informado(tmp_path):
    d, _ = _com_vr(tmp_path, _regra("Refeição", uso="restaurantes", estrategia="almoço", recarga_dia=26))
    r = vr.resumo(d, HOJE)
    ref = r["secoes"][0]
    assert [c["situacao"] for c in r["ciclos"]] == ["parcial", "completo", "em andamento"]
    assert [c["gasto"]["Refeição"] for c in r["ciclos"]] == [50.0, 40.0, 300.0]   # transferência não é gasto
    assert r["ciclos"][1]["gasto"]["Alimentação"] == 0.0                          # compra cancelada se anula
    assert (ref["saldo"], ref["saldo_origem"]) == (1560.0, "minimo")              # 1.510 mais os 50 que tinha de haver antes
    assert (ref["proxima_recarga"], ref["proxima_origem"], ref["dias_ate_recarga"]) == ("2026-12-26", "dita por você", 21)
    assert any(p.startswith("Alimentação: diga onde") for p in r["pendencias"]) and not any(p.startswith("Refeição: diga") for p in r["pendencias"])
    d["vr_saldo"] = [{"secao": "refeicao", "informado_em": "2026-11-27", "saldo": 2000.0}]
    ref = vr.resumo(d, HOJE)["secoes"][0]
    assert (ref["saldo"], ref["saldo_origem"], ref["por_dia"]) == (1700.0, "informado", 80.95)


def test_saldo_informado_vira_linha_da_aba(tmp_path):
    gravar(dados_ficticios(), tmp_path)
    r = main(["vr-saldo", "--dados", str(tmp_path), "--hoje", "2026-12-05", "--saldo", "refeiçao=1.234,56", "--saldo", "Multi=10.5"])
    assert r["acrescentar_linhas"] == [["Refeição", "'2026-12-05", 1234.56], ["Multi", "'2026-12-05", 10.5]]
    assert "erro" in main(["vr-saldo", "--dados", str(tmp_path)])


def test_onboarding_pergunta_e_quem_nao_tem_vr_nao_ve_a_aba(tmp_path):
    from forecast.onboarding import pendencias
    ids = lambda d: [p["id"] for p in pendencias(d, HOJE) if p["id"].startswith("vr")]
    d = dados_ficticios()
    assert ids(d) == ["vr"] and vr.resumo(d, HOJE)["usa"] is None
    d["premissa"].append({"chave": "vr_usa", "valor": "nao"})
    assert ids(d) == [] and vr.resumo(d, HOJE)["usa"] is False
    d, _ = _com_vr(tmp_path)
    assert ids(d) == ["vr_secoes", "vr_estrategia"]


def test_dashboard_leva_a_aba_vr_com_o_aviso_de_extracao_manual(tmp_path):
    html = gerar(_com_vr(tmp_path)[0], HOJE)
    dados = json.loads(re.search(r"const RAW=(\{.*?\});const FT=", html, re.S).group(1))
    assert 'data-tab="vr"' in html and "a extração é manual" in html
    assert dados["vr"]["entra_no_caixa"] is False and len(dados["vr"]["movimentos"]) == 10
