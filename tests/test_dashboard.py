import json, re
from forecast.dashboard import gerar, gasto_por_caixinha
from tests.fixtures import dados_ficticios, HOJE


def test_dashboard_e_um_html_com_os_dados_embutidos():
    html = gerar(dados_ficticios(), HOJE)
    assert html.startswith("<!DOCTYPE html>") and "__DATA__" not in html
    dados = json.loads(re.search(r"const D=(\{.*?\});const f=", html, re.S).group(1))
    assert dados["saldo_caixa"] == 5000.0 and set(dados["serie"]) >= {"sem_variavel", "regra_de_tres"}


def test_gasto_por_caixinha_exclui_pagamento_de_fatura():
    d = dados_ficticios()
    d["transacao"].append({**d["transacao"][0], "id_externo": "z", "descricao": "Pagamento de fatura", "valor": -999.0,
                           "data": "2026-11-16", "caixinha_id": ""})
    g = gasto_por_caixinha(d, HOJE, 2)
    assert g["2026-11"]["Fixos"] == 1240.0 and g["2026-11"]["Sem caixinha"] == 0.0
