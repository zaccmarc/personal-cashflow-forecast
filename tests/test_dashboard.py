import json, re
from forecast.dashboard import gerar, gasto_por_caixinha
from tests.fixtures import dados_ficticios, HOJE


def test_dashboard_e_um_html_com_os_dados_embutidos():
    html = gerar(dados_ficticios(), HOJE)
    assert html.startswith("<!DOCTYPE html>") and "__DATA__" not in html
    dados = json.loads(re.search(r"const RAW=(\{.*?\});const FT=", html, re.S).group(1))
    assert dados["saldo_caixa"] == 5000.0 and set(dados["serie"]) >= {"sem_variavel", "regra_de_tres"}


def test_gasto_por_caixinha_exclui_pagamento_de_fatura():
    d = dados_ficticios()
    d["transacao"].append({**d["transacao"][0], "id_externo": "z", "descricao": "Pagamento de fatura", "valor": -999.0,
                           "data": "2026-11-16", "caixinha_id": ""})
    g = gasto_por_caixinha(d, HOJE, 2)
    assert g["2026-11"]["Fixos"] == 1240.0 and g["2026-11"]["Sem caixinha"] == 0.0


def test_calculadora_celular_leva_so_o_necessario():
    from forecast.dashboard import gerar_calculadora
    html = gerar_calculadora(dados_ficticios(), HOJE)
    assert "__DATA__" not in html and "viewport" in html
    assert "transacoes" not in html and "gasto_tipos" not in html


def test_modelo_da_planilha_lista_todas_as_abas():
    from forecast.tools import main
    r = main(["modelo-planilha"])
    assert set(r["abas"]) == {"transacao", "conta", "categoria", "caixinha", "saldo_snapshot", "fatura", "raw_extracao",
                              "decisao", "premissa", "previsao", "compra", "orcamento_mensal", "vr_transacao"}
    assert r["premissas_padrao"]["cartao_dia_fechamento"] == 16


def test_menu_lateral_tem_atalhos_em_cada_aba():
    import re
    from pathlib import Path
    h = (Path(__file__).parent.parent / "dashboard" / "template.html").read_text()
    abas = set(re.findall(r'<button[^>]*data-tab="(\w+)"', h))
    atalhos = re.findall(r'<a data-t="(\w+)" href="#([\w-]+)"', h)
    assert {t for t, _ in atalhos} == abas
    assert all(h.count(f'id="{i}"') == 1 for _, i in atalhos)


def _embutido(d):
    return json.loads(re.search(r"const RAW=(\{.*?\});const FT=", gerar(d, HOJE), re.S).group(1))


def test_forecasting_segue_o_plano_da_aba_compras():
    d = dados_ficticios()
    d["premissa"] += [{"chave": "plano_livre_mensal_brl", "valor": "300"}, {"chave": "plano_livre_inicio", "valor": "2026-12"}]
    d["decisao"] += [{"id": "p1", "tipo": "plano_gasto", "alvo": "Feira", "valor_json": '{"valor": 40, "dia_semana": "sexta"}', "ativa": "SIM"},
                     {"id": "p2", "tipo": "plano_meta", "alvo": "Viagem", "valor_json": '{"regra": "sobra_zero", "dia": 30}', "ativa": "SIM"}]
    d["compra"] = [{"id": "c1", "nome": "Livro", "valor": 90, "forma": "debito", "parcelas": 1, "data": "2026-12-10", "status": "planejada"}]
    r = _embutido(d)
    s, c = r["serie"]["plano"], r["meses"]["cenarios"]["300|0"]["meses"]
    fins = {m["mes"]: x["fim"] for m, x in zip(r["meses"]["meses"], c)}
    assert s["2026-12-31"] == fins["2026-12"]   # as duas abas fecham o mês com o mesmo saldo
    saldo = r["saldo_caixa"]
    for dia in sorted(s):   # e cada dia fecha com os itens que mostra
        saldo += sum(i["valor"] for i in r["calendario"][dia]["plano"])
        assert abs(saldo - s[dia]) < 0.05
    assert "Livro" in {i["descricao"] for i in r["calendario"]["2026-12-10"]["plano"]}
    assert "teto" not in r["serie"] and r["comportamento"][0]["cenario"] == "plano"


def test_sem_plano_o_forecasting_fica_como_antes():
    r = _embutido(dados_ficticios())
    assert "plano" not in r and "plano" not in r["serie"] and "teto" in r["serie"]
