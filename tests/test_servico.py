import json, copy
from datetime import date
from forecast.servico import calcular, montar_filtro, carregar_dir
from forecast.variavel import media_longa, regra_de_tres, regressao, e_parcela
from forecast.decisoes import naturezas, eventos_decididos, ler_decisoes
from forecast.modelos import Compromisso
from forecast import tools
from tests.fixtures import dados_ficticios, gravar, HOJE


def test_regra_de_tres_media_diaria():
    serie = [(date(2026, 12, 1) + __import__("datetime").timedelta(days=i), 30.0) for i in range(5)]
    r = regra_de_tres(serie, date(2026, 12, 5), 90, date(2026, 12, 1))
    assert r["estimado_dia"] == 30.0 and r["base_dias"] == 5


def test_media_longa_usa_a_janela_maior():
    from datetime import timedelta
    hoje = date(2026, 12, 5)
    serie = [(hoje - timedelta(days=i), 10.0 if i < 90 else 40.0) for i in range(180)]   # gastava mais antes
    ini = hoje - timedelta(days=179)
    assert regra_de_tres(serie, hoje, 90, ini)["estimado_dia"] == 10.0
    assert media_longa(serie, hoje, 180, 90, ini) == {"estimado_dia": 25.0, "base_dias": 180, "total_na_base": 4500.0}
    assert media_longa(serie, hoje, 180, 90, hoje - timedelta(days=89)) is None   # sem histórico a mais, seria o mesmo número


def test_regressao_acha_a_tendencia():
    from datetime import timedelta
    hoje, serie = date(2026, 12, 5), []
    for k in range(8):   # semana k (0 = mais antiga) gasta 70 + 7k por semana
        for j in range(7):
            serie.append((hoje - timedelta(days=7 * (8 - k) - 1 - j), (70 + 7 * k) / 7))
    r = regressao(serie, hoje, 12, hoje - timedelta(days=60), 14)
    assert r["tendencia_por_semana"] == 7.0 and r["semanas_na_base"] == 8
    assert r["proxima_semana"] == 126.0


def test_regressao_sem_base():
    assert regressao([], date(2026, 12, 5), 12, date(2026, 11, 20), 14) is None


def test_parcela_nao_e_recorrente_nem_variavel():
    assert e_parcela("CELULAR 2/10") and not e_parcela("MERCADO 99")


def test_decisao_do_usuario_vence_o_padrao_do_auvp():
    d = dados_ficticios()
    nat, origem = naturezas(d["caixinha"], ler_decisoes(d["decisao"]))
    assert nat == {"1": "fixo", "2": "variavel"} and origem["1"] == "definida por você"
    d["decisao"][0]["ativa"] = "NAO"
    nat, origem = naturezas(d["caixinha"], ler_decisoes(d["decisao"]))
    assert nat["1"] == "variavel" and "não confirmado" in origem["1"]


def test_quitacao_sem_dia_vira_aviso_e_com_dia_vira_evento():
    d = {"id": "q", "tipo": "quitacao_plano", "alvo": "x", "ativa": "SIM",
         "valor_json": '{"pagamento_planejado_brl":500,"mes_pagamento":"2026-12","dia_pagamento":null}'}
    ev, av = eventos_decididos(ler_decisoes([d]))
    assert ev == [] and "sem dia definido" in av[0]
    d["valor_json"] = d["valor_json"].replace("null", "9")
    ev, av = eventos_decididos(ler_decisoes([d]))
    assert ev[0].data == date(2026, 12, 9) and ev[0].valor == -500.0 and av == []


def test_recorrente_declarado_gera_um_evento_por_mes():
    d = {"id": "r", "tipo": "recorrente_manual", "alvo": "assinatura mensal", "ativa": "SIM",
         "valor_json": '{"descricao":"assinatura mensal","valor":-85,"dia":12}'}
    ev, av = eventos_decididos(ler_decisoes([d]), date(2026, 12, 5), date(2027, 2, 4))
    assert [(e.data, e.valor) for e in ev] == [(date(2026, 12, 12), -85.0), (date(2027, 1, 12), -85.0)] and av == []
    assert eventos_decididos(ler_decisoes([d]))[0] == []   # sem período, nada é gerado


def test_saldo_usa_so_o_snapshot_mais_recente_de_cada_conta():
    d = dados_ficticios()
    base = calcular(d, HOJE)["saldo_caixa"]
    antigo = [{**s, "extraido_em": "2020-01-01T00:00:00+00:00", "saldo": "999999"} for s in d["saldo_snapshot"]]
    d["saldo_snapshot"] = antigo + d["saldo_snapshot"]
    assert calcular(d, HOJE)["saldo_caixa"] == base


def test_calendario_bate_com_os_eventos_e_a_fatura_fecha_a_conta():
    r = calcular(dados_ficticios(), HOJE, serie=True)
    cal = r["calendario"]
    itens = [i for dia in cal.values() for i in dia["itens"]]
    assert round(sum(i["valor"] for i in itens), 2) == round(sum(e["valor"] for e in r["eventos"]), 2)
    for i in itens:
        if i["tipo"] == "fatura":
            assert round(i["parcelas"] + i["compras"], 2) == i["valor"]
    ultimo = max(cal)
    assert cal[ultimo]["saldo"]["sem_variavel"] == r["saldo_final"]


def test_comportamento_teto_zera_no_dia_critico_e_historico_pode_estourar():
    r = calcular(dados_ficticios(), HOJE, serie=True)
    c = {x["cenario"]: x for x in r["comportamento"]}
    assert abs(c["teto"]["menor_saldo"]) < 0.1 * max(c["teto"]["por_dia"], 1) + 1   # teto: nunca abaixo da reserva
    assert c["teto"]["primeiro_dia_abaixo_da_reserva"] is None
    assert c["teto"]["por_dia"] == r["teto_sem_gasto_variavel"]["por_dia"]
    assert c["regra_de_tres"]["por_dia"] == r["gasto_variavel"]["regra_de_tres"]["estimado_dia"]
    assert r["calendario"][max(r["calendario"])]["saldo"]["teto"] == c["teto"]["saldo_final"]


def test_gasto_por_tipo_nao_conta_transferencia_entre_contas_proprias():
    from forecast.dashboard import gasto_por_tipo
    d = dados_ficticios()
    base = gasto_por_tipo(d, HOJE)
    linha = dict(d["transacao"][0])
    mes = str(linha["data"])[:7]
    d["transacao"].append({**linha, "id_externo": "x-transf", "descricao": "Transferência entre contas próprias",
                           "valor": -500.0, "interna": 0, "ignorada": 0})
    assert gasto_por_tipo(d, HOJE)["totais"] == base["totais"]


def test_calculo_completo_sobre_dados_ficticios():
    r = calcular(dados_ficticios(), HOJE)
    assert r["saldo_caixa"] == 5000.0 and not r["recorte_de_gasto"]
    assert r["gasto_variavel"]["regra_de_tres"]["estimado_dia"] == 30.0   # só o cartão "Livre"; parcela e fixos ficam de fora
    ev = {(e["data"], e["origem"]) for e in r["eventos"]}
    assert ("2026-12-10", "recorrente") in ev       # aluguel
    assert any(o == "fatura" for _, o in ev)
    assert r["teto_sem_gasto_variavel"]["por_dia"] > r["posso_gastar_alem_do_habitual"]["regra_de_tres"]["por_dia"]
    assert r["definicoes_usadas"]["natureza_das_caixinhas"]["Fixos"].startswith("fixo (definida por você)")


def test_cenario_reduz_o_saldo_exatamente_e_nao_grava():
    d = dados_ficticios()
    copia = copy.deepcopy(d)
    base = calcular(d, HOJE)
    sim = calcular(d, HOJE, eventos_extra=[Compromisso(date(2026, 12, 9), "x", -1000.0, "cenario")])
    assert round(base["saldo_final"] - sim["saldo_final"], 2) == 1000.0
    assert d == copia


def test_filtro_por_caixinha_e_recorte_de_gasto():
    d = dados_ficticios()
    r = calcular(d, HOJE, montar_filtro(d, caixinhas=["Fixos"]))
    assert r["recorte_de_gasto"] and "teto_sem_gasto_variavel" not in r
    assert r["gasto_variavel"]["regra_de_tres"]["estimado_dia"] == 0.0   # Fixos é natureza fixo
    assert any("aluguel" in e["descricao"] for e in r["comprometido_no_recorte"])
    r2 = calcular(d, HOJE, montar_filtro(d, caixinhas=["Livre"]))
    assert r2["gasto_variavel"]["regra_de_tres"]["estimado_dia"] == 30.0


def test_filtro_de_conta_muda_a_base_do_caixa():
    d = dados_ficticios()
    r = calcular(d, HOJE, montar_filtro(d, contas=["Banco"]))
    assert r["saldo_caixa"] == 5000.0 and not r["recorte_de_gasto"]
    r = calcular(d, HOJE, montar_filtro(d, contas=["Cartão"]))
    assert r["saldo_caixa"] == 0.0


def test_cli_devolve_json_e_nao_altera_arquivos(tmp_path):
    gravar(dados_ficticios(), tmp_path)
    antes = {p.name: p.read_text() for p in tmp_path.iterdir()}
    for cmd in (["posso-gastar"], ["saldo"], ["proximos"], ["cenario", "--pagar", "500", "--dia", "2026-12-09"],
                ["registrar-previsao"], ["avaliar"], ["posso-gastar", "--caixinha", "Livre"]):
        out = tools.main([*cmd, "--dados", str(tmp_path), "--hoje", HOJE.isoformat()])
        json.dumps(out, default=str)
    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == antes


def test_celulas_vazias_ficam_vazias():
    from forecast.pipeline import para_celulas
    r = para_celulas("transacao", [{"descricao": "=SOMA(1)", "valor": -1, "caixinha_id": "", "data": "2026-12-01"}])[0]
    assert r[4] == "'=SOMA(1)" and r[11] == "" and r[3] == "'2026-12-01"


def test_decisao_com_data_passada_nao_entra_nos_eventos():
    d = dados_ficticios()
    d["decisao"].append({"id": "velha", "tipo": "evento_futuro", "alvo": "x", "ativa": "SIM",
                         "valor_json": '{"data":"2026-11-20","valor":-900,"descricao":"já paga"}'})
    r = calcular(d, HOJE)
    assert not any(e["descricao"] == "já paga" for e in r["eventos"])
    assert round(sum(e["valor"] for e in r["eventos"]), 2) == round(r["saldo_final"] - r["saldo_caixa"], 2)


def test_recorrente_do_cartao_sai_na_fatura_e_nao_no_dia_da_cobranca():
    d = dados_ficticios()
    cartao = next(c["id_externo"] for c in d["conta"] if c["tipo"] == "CREDIT")
    d["transacao"] = [t for t in d["transacao"] if t["conta_id_externo"] != cartao]
    modelo = d["transacao"][0]
    for m in (8, 9, 10, 11):
        for dia, desc, v in ((5, "Musica Mensal", -20.0), (20, "Video Mensal", -30.0)):
            d["transacao"].append({**modelo, "id_externo": f"{desc}{m}", "data": f"2026-{m:02d}-{dia:02d}", "descricao": desc,
                                   "valor": v, "conta_id_externo": cartao, "interna": 0, "ignorada": 0})
    d["premissa"] = [p for p in d["premissa"] if p["chave"] != "horizonte_dias"] + [{"chave": "horizonte_dias", "valor": "80"}]
    r = calcular(d, date(2026, 12, 1), serie=True)
    assert not [e for e in r["eventos"] if "mensal" in e["descricao"].lower()]
    # 05/12 e 20/11 na fatura de 16/12; 20/12 e 05/01 na de 16/01; 20/01 e 05/02 na de 16/02
    assert {e["data"]: e["valor"] for e in r["eventos"] if e["origem"] == "fatura"} == {
        "2026-12-16": -50.0, "2027-01-16": -50.0, "2027-02-16": -50.0}
    assert {e["data"] for e in r["cartao_previsto"]} >= {"2026-12-05", "2026-12-20", "2027-01-05"}
    det = next(i for i in r["calendario"]["2027-01-16"]["itens"] if i["tipo"] == "fatura")["detalhe"]
    assert sum(i["valor"] for i in det) == -50.0
