"""Visão mês a mês: meses reais, plano, regras que se repetem e quanto guardar. Só dados fictícios."""
import json, shutil, subprocess, pytest
from datetime import date
from forecast.dashboard import gerar
from forecast.meses import dia_da_fatura, ocorrencias, resumo, visao_mensal
from forecast.servico import calcular
from forecast.tools import main
from tests.fixtures import BANK, CARD, HOJE, dados_ficticios, gravar


def _dados(*decisoes, compras=(), tx=()):
    d = dados_ficticios()
    d["premissa"].append({"chave": "plano_livre_inicio", "valor": "2027-01"})   # o acompanhamento tem teste próprio
    d["decisao"] += [{"id": f"p{i}", "tipo": t, "alvo": a, "valor_json": json.dumps(v), "ativa": "SIM"} for i, (t, a, v) in enumerate(decisoes)]
    d["compra"] = [{"id": f"c{i}", "status": "planejada", "caixinha": "Livre", "parcelas": 1, **c} for i, c in enumerate(compras)]
    for i, (dia, desc, v, *r) in enumerate(tx):
        d["transacao"].append({**d["transacao"][0], "id_externo": f"t{i}", "data": dia, "descricao": desc, "valor": v,
                               "conta_id_externo": r[0] if r else BANK, "caixinha_id": r[1] if len(r) > 1 else ""})
    return d


def _mes(r, k):
    return next(m for m in r["meses"] if m["mes"] == k)


def _linha(m, grupo, nome):
    return next((l for l in m["detalhe"][grupo] if l["nome"] == nome), None)


def test_regras_de_repeticao():
    de, ate = date(2027, 1, 1), date(2027, 3, 31)
    dias = lambda v: [x.isoformat()[5:] for x in ocorrencias(v, de, ate)]
    assert dias({"dia": 31}) == ["01-31", "02-28", "03-31"]
    assert dias({"dia_semana": "quinta", "semana": "ultima"}) == ["01-28", "02-25", "03-25"]
    assert dias({"dia_semana": "sábado", "semana": 1}) == ["01-02", "02-06", "03-06"]
    assert dias({"dia_semana": "domingo", "inicio": "2027-03", "fim": "2027-03-14"}) == ["03-07", "03-14"]
    assert dias({"data": "2027-02-10"}) == ["02-10"] and dias({"data": "2027-05-10"}) == []
    with pytest.raises(ValueError):
        ocorrencias({"valor": 10}, de, ate)
    assert dia_da_fatura(date(2026, 12, 15), 16, 16) == date(2026, 12, 16)
    assert dia_da_fatura(date(2026, 12, 16), 16, 16) == date(2027, 1, 16)
    assert dia_da_fatura(date(2026, 12, 20), 5, 12) == date(2027, 1, 12) and dia_da_fatura(date(2026, 12, 4), 25, 5) == date(2027, 1, 5)


def test_meses_reais_fecham_com_o_saldo_do_banco():
    r = resumo(_dados(), HOJE)
    assert [m["mes"] for m in r["meses"]][::11] == ["2026-07", "2027-06"]
    nov, dez = _mes(r, "2026-11"), _mes(r, "2026-12")
    assert (nov["entrou"], nov["gastos"], nov["resultado"], nov["terminou_com"]) == (4000.0, -1240.0, 2760.0, 5000.0)
    assert nov["situacao"] == "real" and dez["situacao"] == "em andamento"
    antes = 0
    for m in r["meses"]:   # cada mês começa onde o anterior terminou
        assert not antes or round(m["terminou_com"] - m["resultado"], 2) == antes
        antes = m["terminou_com"]
        assert round(m["entrou"] + m["gastos"] + m["metas"], 2) == m["resultado"]


def test_fatura_bate_com_o_motor_e_as_parcelas_seguem_ate_o_fim():
    d = _dados()
    f = {e["data"]: e["valor"] for e in calcular(d, HOJE)["eventos"] if e["origem"] == "fatura"}
    r = resumo(d, HOJE)
    for dia, v in f.items():
        assert _linha(_mes(r, dia[:7]), "gasto", "Fatura do cartão")["valor"] == v
    assert ["CELULAR 5/10", -100.0] in _linha(_mes(r, "2027-04"), "gasto", "Fatura do cartão")["partes"]
    declarada = _dados(("evento_futuro", "CELULAR 3/10", {"data": "2027-01-20", "valor": -100, "descricao": "CELULAR 3/10"}))
    assert _linha(_mes(resumo(declarada, HOJE), "2027-04"), "gasto", "Fatura do cartão") is None   # quem declarou manda: não conta em dobro


def test_plano_usa_compras_regras_e_cartao_so_na_fatura():
    d = _dados(("plano_gasto", "Feira", {"valor": 40, "dia_semana": "sexta", "inicio": "2027-01"}),
               ("plano_gasto", "Curso", {"valor": 80, "dia": 20, "forma": "cartao", "inicio": "2027-01"}),
               ("plano_gasto", "Sem data", {"valor": 9}),
               compras=[{"nome": "Tênis", "valor": 300, "forma": "debito", "data": "2027-02-10"},
                        {"nome": "Sofá", "valor": 900, "forma": "parcelado", "parcelas": 3, "data": "2027-01-20"},
                        {"nome": "Atrasada", "valor": 40, "forma": "debito", "data": "2026-11-01"},
                        {"nome": "Já veio", "valor": 70, "forma": "debito", "status": "comprada", "comprada_em": "2026-12-04", "transacao_id": "1"},
                        {"nome": "Sem preço", "valor": "", "forma": "debito", "data": "2027-02-01"}])
    r = resumo(d, HOJE)
    jan, fev = _mes(r, "2027-01"), _mes(r, "2027-02")
    assert _linha(jan, "gasto", "Feira")["valor"] == -200.0 and _linha(fev, "gasto", "Feira")["valor"] == -160.0
    partes = dict(map(tuple, _linha(fev, "gasto", "Fatura do cartão")["partes"]))
    assert partes["Curso"] == -80.0 and partes["Sofá 1/3"] == -300.0
    assert not _linha(jan, "gasto", "Curso") and _linha(fev, "gasto", "Tênis")["valor"] == -300.0
    assert _linha(_mes(r, "2026-12"), "gasto", "Atrasada")["valor"] == -40.0
    assert not any(_linha(m, "gasto", n) for m in r["meses"] for n in ("Já veio", "Sem preço"))
    assert any("Sem data" in a for a in r["avisos"])
    assert calcular(d, HOJE) == calcular({**d, "decisao": d["decisao"][:2], "compra": []}, HOJE)   # o plano não mexe no "posso gastar"


def test_quanto_guardar():
    meta = lambda **v: _dados(("plano_meta", "Reserva", {"dia": 30, "inicio": "2027-02", **v}), ("plano_gasto", "Teto", {"valor": 450, "data": "2027-01-30", "teto": True}))
    r = resumo(meta(regra="sobra_zero"), HOJE)
    assert [m["resultado"] for m in r["meses"][7:]] == [0.0] * 5 and _mes(r, "2027-01")["metas"] == 0
    assert _mes(r, "2027-02")["metas"] == -(_mes(r, "2027-02")["entrou"] + _mes(r, "2027-02")["gastos"])
    v = visao_mensal(meta(regra="maximo", opcoes=[2000]), HOJE)
    assert v["regras"] == ["O máximo possível", "Sobra zero no mês", "O máximo possível, com folga de R$ 300", "R$ 2.000 por mês"]
    assert 0 <= v["cenarios"]["0|0"]["min"] < 10 and 300 <= v["cenarios"]["0|2"]["min"] < 310
    guarda = lambda c: sum(m["dep"] for m in c["meses"])
    assert guarda(v["cenarios"]["0|0"]) > guarda(v["cenarios"]["0|1"]) > guarda(v["cenarios"]["250|1"])
    livre = [m["livre"] for m in v["cenarios"]["250|0"]["meses"]]
    assert livre[:7] == [0] * 7 and livre[7] == 250.0   # nem no passado, nem no mês corrente, nem no mês que já tem teto
    assert visao_mensal(meta(regra="tudo"), HOJE)["meta"] is None
    assert not visao_mensal(_dados(), HOJE)["tem_regras"]


def test_resumo_e_recomendacao():
    apertado = _dados(("plano_meta", "Reserva", {"regra": "sobra_zero", "inicio": "2027-01"}), ("evento_futuro", "x", {"data": "2026-12-28", "valor": -3000}),
                      compras=[{"nome": "Sofá", "valor": 900, "forma": "debito", "data": "2027-02-10"}, {"nome": "Mesa", "valor": 600, "forma": "debito", "data": "2027-03-10"}])
    apertado["premissa"].append({"chave": "plano_livre_mensal_brl", "valor": "500"})
    v = visao_mensal(apertado, HOJE)
    c = v["cenarios"]["500|0"]
    e = c["estrategia"]
    assert e["ok"] and c["min"] >= 0 and "as 2 compras da lista (R$ 1.500)" in e["titulo"]
    assert v["livre_padrao"] == 500 and e["limites"][0]["texto"].endswith("R$ 500 no mês")
    assert any("se tudo fosse comprado agora" in p for p in e["pontos"])
    guarda = sum(m["dep"] for m in c["meses"])
    assert guarda == sum(m["dep"] for m in v["cenarios"]["0|0"]["meses"]) - 6 * 500   # o gasto livre sai do que se guarda
    assert any(f"{guarda:,.0f}".replace(",", ".") in p for p in e["pontos"])
    falta = visao_mensal(_dados(("plano_gasto", "Reforma", {"valor": 9000, "dia": 12})), HOJE)["cenarios"]["0|0"]["estrategia"]
    assert not falta["ok"] and "falta dinheiro" in falta["titulo"] and falta["recomendacao"][0].startswith("Para fechar")


def _janeiro(gastos, *decisoes, livre=500, hoje=date(2027, 1, 20)):
    """20/01: salário e aluguel já passaram; o saldo do banco já reflete os gastos na conta."""
    d = _dados(("plano_meta", "Reserva", {"regra": "sobra_zero", "inicio": "2027-01"}), *decisoes,
               tx=[("2026-12-10", "ALUGUEL", -1200.0, BANK, "1"), ("2027-01-05", "SALARIO EMPRESA", 4000.0), ("2027-01-10", "ALUGUEL", -1200.0, BANK, "1"), *gastos])
    d["premissa"].append({"chave": "plano_livre_mensal_brl", "valor": str(livre)})
    d["saldo_snapshot"][0]["saldo"] = 7000 + sum(g[2] for g in gastos if len(g) < 4 or g[3] == BANK)
    return visao_mensal(d, hoje)


def test_mes_em_andamento_desconta_o_que_ja_foi_gasto():
    sem = _janeiro([])
    v = _janeiro([("2027-01-08", "BAR", -200.0), ("2027-01-18", "CINEMA", -120.0, CARD, "2")])
    c, e = v["cenarios"]["500|0"], v["cenarios"]["500|0"]["estrategia"]
    assert v["outras_coisas"]["usado"] == 320 and [i[0] for i in v["outras_coisas"]["itens"]] == ["BAR", "CINEMA"]
    assert e["mes_atual"]["usado"] == 320 and e["mes_atual"]["limite"] == 500 and e["mes_atual"]["resta"][-1] == ["2027-01-31", 180.0]
    i = next(i for i, m in enumerate(v["meses"]) if m["mes"] == "2027-01")
    assert c["meses"][i]["livre"] == 180 and c["meses"][i + 1]["livre"] == 500
    # o que foi gasto na conta dentro do limite não muda quanto se guarda; o cartão depois do fechamento sai em fevereiro
    dep = lambda x: [m["dep"] for m in x["cenarios"]["500|0"]["meses"]][i:i + 2]
    assert dep(v)[0] == dep(sem)[0] + 120 and dep(v)[1] == dep(sem)[1] - 120


def test_passou_do_limite_sai_do_mes_e_depois_da_meta():
    sem, v = _janeiro([]), _janeiro([("2027-01-08", "BAR", -650.0)])
    c = v["cenarios"]["500|0"]
    i = next(i for i, m in enumerate(v["meses"]) if m["mes"] == "2027-01")
    assert c["meses"][i]["livre"] == 0 and c["estrategia"]["mes_atual"]["passou"] == 150
    assert c["meses"][i]["dep"] == sem["cenarios"]["500|0"]["meses"][i]["dep"] - 150
    assert any("passou R$ 150 do limite de janeiro" in r and "guarda menos" in r for r in c["estrategia"]["recomendacao"])
    fev = _janeiro([("2027-01-08", "BAR", -650.0)], hoje=date(2027, 2, 3))
    assert fev["mes_passado"]["passou"] == 150 and fev["outras_coisas"]["usado"] == 0


def test_planejado_nao_conta_como_outras_coisas():
    feira = ("plano_gasto", "Feira", {"valor": 40, "dia_semana": "terca", "inicio": "2027-01"})   # 5, 12 e 19 já passaram
    passeio = ("plano_gasto", "Passeio de barco", {"valor": 100, "dia": 25})
    v = _janeiro([("2027-01-12", "FEIRA LIVRE", -50.0), ("2027-01-06", "PIX PARA CPF", -90.0), ("2027-01-19", "BARCO TURISMO", -100.0),
                  ("2027-01-15", "SOFA 2/5", -300.0), ("2027-01-16", "ESTORNO LOJA", 5.0)], feira, passeio)
    o = v["outras_coisas"]
    assert o["usado"] == 15   # 90 do Pix + 10 acima da feira - 5 de estorno - 2 feiras que o extrato não mostra pelo nome
    assert o["acima_do_planejado"] == 10 and [x["data"] for x in o["nao_reconhecidos"]] == ["2027-01-05", "2027-01-19"]
    jan = _mes(v, "2027-01")
    assert not any(l["nome"] == "Passeio de barco" for l in jan["detalhe"]["gasto"])   # pago antes do dia: não sai de novo


def test_tetos_do_mes_em_andamento():
    tetos = [("plano_gasto", "Teto", {"valor": x, "data": d, "teto": True}) for x, d in ((200, "2027-01-14"), (300, "2027-01-31"))]
    v = _janeiro([("2027-01-08", "BAR", -260.0)], *tetos, livre=0, hoje=date(2027, 1, 9))
    a = v["cenarios"]["0|0"]["estrategia"]["mes_atual"]
    assert a["limite"] == 500 and a["resta"] == [["2027-01-14", 0.0], ["2027-01-31", 240.0]]
    antes = _janeiro([], livre=500, hoje=date(2026, 12, 15))   # o limite só começa em janeiro
    assert antes["outras_coisas"] is None and antes["cenarios"]["500|0"]["estrategia"]["mes_atual"] is None


def test_vencido_que_o_extrato_ainda_nao_mostra_continua_a_pagar():
    conta = ("recorrente_manual", "Condomínio", {"valor": -350, "dia": 3})
    evento = ("evento_futuro", "Curso", {"data": "2026-12-05", "valor": -800})
    r = calcular(_dados(conta, evento), HOJE)
    assert {(e["descricao"], e["data"]) for e in r["eventos"] if e["data"] == "2026-12-06"} == {("Condomínio", "2026-12-06"), ("Curso", "2026-12-06")}
    assert sum("ainda não apareceu no extrato" in a for a in r["avisos"]) == 2
    pago = calcular(_dados(conta, evento, tx=[("2026-12-04", "PIX PARA CPF", -350.0), ("2026-12-05", "PIX PARA CPF", -800.0)]), HOJE)
    assert not [e for e in pago["eventos"] if e["data"] == "2026-12-06"]
    antigo = calcular(_dados(("evento_futuro", "Curso", {"data": "2026-12-01", "valor": -800})), HOJE)
    assert not [e for e in antigo["eventos"] if e["descricao"] == "Curso"]   # mais de 3 dias: já deve estar no saldo


def test_gasto_planejado_do_mes_que_o_extrato_ainda_nao_mostra_continua_a_sair():
    passe = ("plano_gasto", "Passe de onibus", {"valor": 90, "dia": 5})
    sai = lambda v: sum(g["valor"] for g in _mes(v, "2026-12")["detalhe"]["gasto"] if g["nome"] == "Passe de onibus")
    assert sai(visao_mensal(_dados(passe), HOJE)) == -90   # vence hoje e não apareceu: sai amanhã
    pago = visao_mensal(_dados(passe, tx=[("2026-12-05", "PIX PARA CPF", -90.0)]), HOJE)
    assert sai(pago) == 0   # o banco escondeu o nome, mas o valor parecido já saiu
    antigo = ("plano_gasto", "Passe de onibus", {"valor": 90, "dia": 1})
    assert sai(visao_mensal(_dados(antigo), HOJE)) == 0


def test_compra_feita_que_o_extrato_ainda_nao_mostra_sai_uma_vez_so():
    def v(dia, tx=()):
        d = _dados(compras=[{"nome": "Mochila", "valor": 200, "forma": "debito", "status": "comprada", "comprada_em": dia}],
                   tx=[("2026-12-04", "PADARIA", -25.0), *tx])
        d["premissa"] = [p for p in d["premissa"] if p["chave"] != "plano_livre_inicio"] + [{"chave": "plano_livre_inicio", "valor": "2026-12"}]
        r = visao_mensal(d, HOJE)
        return sum(g["valor"] for g in _mes(r, "2026-12")["detalhe"]["gasto"] if g["nome"] == "Mochila"), r["outras_coisas"]["usado"]
    sem = v("2026-11-01")   # antiga: já está no saldo
    assert sem[0] == 0
    for dia in ("2026-12-05", "2026-12-03"):
        assert v(dia) == (-200, sem[1])   # ainda vai sair, e não abate o que já foi gasto em outras coisas
    assert v("2026-12-04", [("2026-12-04", "PIX PARA CPF", -200.0)]) == (0, sem[1])   # já saiu, com o nome escondido
    assert v("2026-12-04", [("2026-12-04", "OUTRA LOJA", -204.0)])[0] == -200   # valor só parecido não é a compra


def test_entradas_extras_reembolso_apelidos_e_aviso_de_lancamento_faltando():
    d = _dados(("entrada_extra", "t0", {"nome": "13º salário"}), ("entrada_extra", "t1", {"nome": "Amigo", "reembolso": True}),
               ("apelidos", "nomes", {"salario empresa": "Salário"}),
               tx=[("2026-11-20", "TRANSFERENCIA", 2000.0), ("2026-11-21", "PIX", 100.0), ("2026-11-22", "Transferência entre contas próprias", -700.0),
                   ("2026-11-22", "Transferência entre contas próprias", 700.0)])
    nov = _mes(resumo(d, HOJE), "2026-11")
    assert (nov["entrou"], nov["do_que_entrou_extra"], nov["gastos"]) == (6000.0, 2000.0, -1140.0)
    assert _linha(nov, "entra", "Salário")["valor"] == 4000.0 and _linha(nov, "entra", "13º salário")
    furo = resumo(_dados(tx=[("2026-07-20", "PIX", 60000.0)]), HOJE)
    assert any("ficado negativa" in a for a in furo["avisos"])


def test_recorrente_declarado_no_cartao_e_recorrente_ignorado():
    d = _dados(("recorrente_manual", "Academia", {"valor": -90, "dia": 20, "forma": "cartao"}), ("ignorar_recorrente", "aluguel", {}))
    r = calcular(d, HOJE)
    assert not any(e["descricao"] in ("Academia", "aluguel") for e in r["eventos"])
    assert {e["data"] for e in r["cartao_previsto"] if e["descricao"] == "Academia"} == {"2026-12-20", "2027-01-20"}
    base = {e["data"]: e["valor"] for e in calcular(_dados(), HOJE)["eventos"] if e["origem"] == "fatura"}
    assert {e["data"]: e["valor"] for e in r["eventos"] if e["origem"] == "fatura"}["2027-01-16"] == base["2027-01-16"] - 90
    # declarado e também achado pelo detector: conta uma vez só; e não se repete se o banco já trouxe a do mês
    dobro = calcular(_dados(("recorrente_manual", "Moradia", {"valor": -1200, "dia": 10, "texto": "aluguel"})), HOJE)
    assert sorted(e["data"] for e in dobro["eventos"] if e["valor"] == -1200) == ["2026-12-10", "2027-01-10"]
    cedo = calcular(_dados(("recorrente_manual", "Moradia", {"valor": -1200, "dia": 10, "texto": "aluguel"}), tx=[("2026-12-04", "ALUGUEL", -1200.0)]), HOJE)
    assert [e["data"] for e in cedo["eventos"] if e["valor"] == -1200] == ["2027-01-10"]


def test_nome_cortado_pelo_banco_nao_vira_duas_assinaturas():
    d = _dados(tx=[(f"2026-{m:02d}-20", "ASSINATURA STREAMIN", -40.0) for m in (9, 10, 11)])
    d["transacao"] = [t for t in d["transacao"] if not (t["descricao"] == "ASSINATURA STREAMING" and t["data"][5:7] in ("09", "10"))]
    ev = [e for e in calcular(d, HOJE)["eventos"] if e["descricao"].startswith("assinatura")]
    assert len(ev) == len({e["data"] for e in ev})


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
def test_pagina_mostra_os_mesmos_numeros_do_comando(tmp_path):
    d = _dados(("plano_meta", "Reserva", {"regra": "sobra_zero", "inicio": "2027-02"}), compras=[{"nome": "Tênis <b>", "valor": 300, "forma": "debito", "data": "2027-02-10"}])
    (tmp_path / "d.html").write_text(gerar(d, HOJE))
    (tmp_path / "r.js").write_text("""
const h=require('fs').readFileSync(process.argv[2],'utf8'),D=JSON.parse(/const RAW=(\\{.*?\\});const FT=/s.exec(h)[1]);
const els={},el=()=>({innerHTML:'',textContent:'',classList:{toggle(){}},setAttribute(){}});
const document={getElementById:i=>els[i]??=el(),querySelectorAll:()=>[]};
new Function('D','document',h.split('/*meses*/')[1].split('</script>')[0])(D,document);
console.log(JSON.stringify(Object.fromEntries(Object.entries(els).map(([k,v])=>[k,v.innerHTML]))));""")
    p = json.loads(subprocess.run(["node", str(tmp_path / "r.js"), str(tmp_path / "d.html")], capture_output=True, text=True, check=True).stdout)
    gravar(d, tmp_path)
    r = main(["meses", "--dados", str(tmp_path), "--hoje", str(HOJE)])
    n = lambda v: f"{abs(v):,.0f}".replace(",", ".")
    assert n(r["meta_guarda_no_plano"]) in p["mfr"] and p["mms"].count("<details") == 7 and p["mmh"].count("<details") == 5
    for m in r["meses"]:
        assert f"R$\u00a0{n(m['terminou_com'])}" in p["mms"] + p["mmh"]
    assert r["estrategia"]["titulo"] in p["mest"]
    assert "Tênis &lt;b&gt;" in p["cpl1"] and "Tênis <b>" not in p["mms"] + p["cpl1"]


def test_qualquer_dia_do_ano_e_base_vazia():
    d = _dados(("plano_meta", "Reserva", {"regra": "maximo"}))
    for hoje in (date(2026, 7, 1), date(2026, 8, 31), date(2026, 12, 31), date(2027, 1, 1), date(2028, 2, 29)):
        v = visao_mensal(d, hoje)
        assert all(len(c["meses"]) == len(v["meses"]) for c in v["cenarios"].values())
    vazia = {**d, "transacao": [], "caixinha": [], "decisao": [], "premissa": []}
    assert [m["situacao"] for m in visao_mensal(vazia, HOJE)["meses"]] == ["em andamento"] + ["plano"] * 6
