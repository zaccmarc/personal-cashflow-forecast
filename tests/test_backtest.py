"""Teste retroativo: não pode olhar o futuro, e a conta do WAPE tem de bater. Só dados fictícios."""
import json
from datetime import date
from forecast import backtest
from forecast.pipeline import de_matriz
from forecast.servico import calcular
from forecast.tools import main
from tests.fixtures import dados_ficticios, gravar

HOJE = date(2026, 12, 5)


def _gasto(d, valor, i):
    return {**dados_ficticios()["transacao"][-2], "id_externo": i, "data": d, "descricao": f"COMPRA AVULSA {i}", "valor": -valor}


def test_gasto_constante_quase_nao_erra():
    r = backtest.testar(dados_ficticios(), HOJE)
    assert [l["mes"] for l in r["por_mes"]["1_mes_a_frente"]] == ["2026-09", "2026-10", "2026-11"]   # 90 dias antes do primeiro
    l = r["por_mes"]["1_mes_a_frente"][1]
    assert l["real"] == 930.0 and l["previsto"] == {"regra_de_tres": 930.0, "media_longa": 930.0, "regressao": 930.0, "mes_anterior": 900.0}
    m = r["resumo"]["1_mes_a_frente"]
    assert m["regra_de_tres"] == {"wape": 0.0, "vies": 0.0, "acertou_mais_em": 3}
    assert m["mes_anterior"]["wape"] == round(100 * (30 + 30 + 30) / (900 + 930 + 900), 1)
    assert r["meses_testados"] == 3 and "pouco" in r["avisos"][0]


def test_previsao_nao_ve_o_futuro():
    a = dados_ficticios()
    b = dados_ficticios()
    b["transacao"].append(_gasto("2026-11-10", 5000, "z"))
    ra, rb = (backtest.testar(d, HOJE)["por_mes"]["1_mes_a_frente"][-1] for d in (a, b))
    assert ra["previsto"] == rb["previsto"] and rb["real"] == ra["real"] + 5000


def test_mesma_estimativa_do_forecast():
    d, origem = dados_ficticios(), date(2026, 10, 31)
    d["transacao"].append(_gasto("2026-10-12", 400, "y"))
    sabia = {**d, "transacao": [t for t in d["transacao"] if t["data"] <= origem.isoformat()]}
    dia = calcular(sabia, origem)["gasto_variavel"]["regra_de_tres"]["estimado_dia"]
    nov = backtest.testar(d, HOJE)["por_mes"]["1_mes_a_frente"][-1]
    assert nov["previsto"]["regra_de_tres"] == round(30 * dia, 2)


def test_comando_e_historico_mais_longo(tmp_path):
    d = dados_ficticios()
    antigas = [t for t in d["transacao"] if t["data"] < "2026-08-01"]
    from forecast.pipeline import para_celulas
    gravar({**d, "transacao": [t for t in d["transacao"] if t["data"] >= "2026-07-20"]}, tmp_path)
    curto = main(["testar-previsao", "--dados", str(tmp_path), "--hoje", "2026-12-05"])
    h = tmp_path / "h"
    assert "extrair" in main(["testar-previsao", "--dados", str(tmp_path), "--historico", str(h)])["erro"]
    h.mkdir()
    (h / "novas.json").write_text(json.dumps({"transacao": para_celulas("transacao", antigas)}))
    longo = main(["testar-previsao", "--dados", str(tmp_path), "--historico", str(h), "--hoje", "2026-12-05"])
    assert curto["meses_testados"] < longo["meses_testados"] == 3
    assert longo["por_mes"] == backtest.testar(d, HOJE)["por_mes"]   # as repetidas não contam duas vezes


def test_id_numerico_do_conector_vira_texto():
    l = de_matriz("transacao", [["id_externo", "valor", "caixinha_id", "conta_id_externo", "descricao"], [123.0, -5.0, 2.0, "abc", 99.0]])[0]
    assert de_matriz("decisao", [["id", "chave"], ["d1", 777.0]])[0]["chave"] == "777"   # decisão que aponta para uma transação
    assert l == {"id_externo": "123", "valor": -5.0, "caixinha_id": "2", "conta_id_externo": "abc", "descricao": "99"}
