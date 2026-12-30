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
    assert ids(d) == ["vr_secoes", "vr_categorias", "vr_estrategia"]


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


def _cat(nome, **v):
    return {"id": "c-" + nome, "tipo": "vr_categoria", "alvo": nome, "valor_json": json.dumps(v), "ativa": "SIM"}


def _com_categorias(tmp_path, *mais):
    return _com_vr(tmp_path, _regra("Refeição", uso="x", estrategia="y"), _regra("Multi", uso="x", estrategia="y"), _regra("Alimentação", uso="x", estrategia="y"),
                   _cat("Outros", ordem=4, secoes=["Multi"]), _cat("Transporte", ordem=1, secoes=["multi"], pct_recarga=10, valor_max=40),
                   _cat("Compra grande", ordem=2, secoes=["Refeição", "Multi"], valor_min=250, reserva=400, reserva_de=["Refeição"], a_confirmar="confirme"),
                   _cat("Comida", ordem=3, secoes=["Refeição", "Alimentação"]), *mais, refeicao=REFEICAO, alimentacao=MERCADO, multi=MULTI)[0]


def test_categorias_cota_reserva_e_limite_por_semana(tmp_path):
    r = vr.resumo(_com_categorias(tmp_path), HOJE)
    assert r["avisos"] == [] and [c["nome"] for c in r["categorias"]] == ["Transporte", "Compra grande", "Comida", "Outros"]
    atual = r["ciclos"][-1]
    # cota de 10% de 500 = 50: cabem 10, 30 e 10; o 45 passa do teto por compra e o 20 passa da cota
    assert atual["por_categoria"] == {"Transporte": 50.0, "Compra grande": 300.0, "Comida": 0.0, "Outros": 65.0}
    for c in r["ciclos"]:
        assert round(sum(c["por_categoria"].values()), 2) == c["total"]
    t, g, c, o = r["categorias"]
    assert (t["resta"], g["resta"], g["por_semana"]) == (0.0, 100.0, None)
    assert (c["resta"], c["separado"], c["por_semana"]) == (1560.0, 100.0, 520.0)   # 1.560 + 100 das duas seções, menos os 100 ainda separados; 21 dias
    assert o["resta"] == 385.0
    assert "Compra grande: confirme" in r["pendencias"]


def test_semanas_fecham_com_os_ciclos_e_o_usuario_corrige_uma_compra(tmp_path):
    d = _com_categorias(tmp_path)
    r = vr.resumo(d, HOJE)
    assert round(sum(w["saiu"] for w in r["semanas"]), 2) == round(sum(c["total"] for c in r["ciclos"]), 2) == 505.0
    assert [w["entrou"] for w in r["semanas"] if w["entrou"]] == [1000.0, 1500.0]   # transferência não é entrada
    assert all(date.fromisoformat(w["de"]).weekday() == 0 for w in r["semanas"])
    alvo = next(m for m in r["movimentos"] if m["valor"] == -45)
    assert alvo["categoria"] == "Outros"
    d["decisao"].append({"id": "k", "tipo": "vr_categoria_compra", "alvo": alvo["id"], "valor_json": '{"categoria": "transporte"}', "ativa": "SIM"})
    por = vr.resumo(d, HOJE)["ciclos"][-1]["por_categoria"]
    assert (por["Transporte"], por["Outros"]) == (45.0, 70.0)   # o que ele disse consome a cota primeiro


def test_sem_regra_e_secao_desconhecida_avisam(tmp_path):
    d, _ = _com_vr(tmp_path, _cat("Só grande", secoes=["Refeição", "Outra"], valor_min=250))
    r = vr.resumo(d, HOJE)
    assert any("Outra" in a for a in r["avisos"]) and any("nenhuma categoria" in p for p in r["pendencias"])
    assert r["ciclos"][0]["por_categoria"]["Sem regra"] == 50.0


def test_recarga_extra_soma_na_cota_e_nao_muda_os_ciclos_antigos(tmp_path):
    d = _com_categorias(tmp_path)
    antes = vr.resumo(d, HOJE)
    d["vr_transacao"].append({"id_externo": "extra", "secao": "Multi", "data": "2026-11-28", "descricao": "Recarga Multi", "valor": 200.0,
                              "tipo": "recarga", "visto_primeira_vez": "2026-12-05"})
    r = vr.resumo(d, HOJE)
    multi = next(s for s in r["secoes"] if s["nome"] == "Multi")
    assert (r["categorias"][0]["limite"], multi["recarga_valor"]) == (70.0, 700.0)   # 10% de 500 + 200
    assert [(c["de"], c["por_categoria"]) for c in r["ciclos"][:-1]] == [(c["de"], c["por_categoria"]) for c in antes["ciclos"][:-1]]
    assert multi["proxima_recarga"] == next(s for s in antes["secoes"] if s["nome"] == "Multi")["proxima_recarga"]
