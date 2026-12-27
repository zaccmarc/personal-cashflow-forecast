"""Aba Compras e base sem digitação: contas da página (JavaScript), baixa pelo extrato e orçamento por mês (Python)."""
import json, shutil, subprocess, pytest
from datetime import date
from forecast.compras import baixas, ler_compras, nova_compra, orcamento_mensal
from forecast.dashboard import gerar, _resultado
from forecast.extracao_cli import alteradas
from forecast.pipeline import ABAS_USUARIO, de_matriz, para_celulas
from forecast.servico import calcular
from forecast.tools import main
from tests.fixtures import dados_ficticios, gravar, HOJE

RUNNER = """
const fs=require('fs'),vm=require('vm');
const [html,D,itens,mes,renda]=[fs.readFileSync(process.argv[2],'utf8'),...process.argv.slice(3).map(x=>JSON.parse(x))];
const P=vm.runInNewContext(html.split('/*plano*/')[1].split('/*fim-plano*/')[0]+';PLANO');
const sim=html.slice(html.indexOf('(function(){const S0=D.serie'),html.indexOf('window.SIM='));
const saidas=vm.runInNewContext('var r;'+sim+'r=saidas})();r',{D});
console.log(JSON.stringify({orc:P.orcamento(itens,mes,renda??P.renda(mes,D),D),renda:P.renda(mes,D),saidas:P.saidas(itens,D.hoje,saidas)}));
"""
sem_node = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")


def _js(tmp_path, itens, mes, renda):
    d = dados_ficticios()
    r = json.loads(json.dumps(_resultado(d, HOJE), default=str))
    r["calendario"] = {}
    r["transacoes"]["itens"] = []
    (tmp_path / "d.html").write_text(gerar(d, HOJE))
    (tmp_path / "r.js").write_text(RUNNER)
    p = subprocess.run(["node", str(tmp_path / "r.js"), str(tmp_path / "d.html"),
                        *(json.dumps(x) for x in (r, itens, mes, renda))], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def _c(valor, forma="debito", parcelas=1, data="2026-12-10", **k):
    return {"id": "a", "nome": "x", "valor": valor, "caixinha": "Livre", "forma": forma, "parcelas": parcelas, "data": data,
            "status": "planejada", "comprada_em": "", "transacao_id": "", "criada_em": "2026-12-01", **k}


@sem_node
def test_orcamento_e_saidas_das_compras(tmp_path):
    itens = [_c(300.0), _c(600.0, "parcelado", 3), _c(999.0, data=""),                      # sem data não conta
             _c(50.0, status="comprada", comprada_em="2026-12-01"),                         # já está nas transações
             _c(80.0, status="comprada", comprada_em="2026-12-05", transacao_id="7"),       # o extrato já trouxe
             _c(70.0, status="comprada", comprada_em="2026-12-05"), _c(10.0, data="2026-11-01")]  # atrasada conta hoje
    dez = _js(tmp_path, itens, "2026-12", 4000.0)
    livre = next(x for x in dez["orc"] if x["nome"] == "Livre")
    assert livre["orc"] == 800.0 and livre["plano"] == 580.0          # 300 + 200 + 70 + 10
    assert livre["gasto"] == 250.0                                    # 5 dias de R$ 30 e a parcela já lançada
    fixos = next(x for x in dez["orc"] if x["nome"] == "Fixos")
    assert fixos["previsto"] == 1240.0 and round(fixos["sobra"], 2) == -840.0
    jan = _js(tmp_path, itens, "2027-01", 4000.0)
    assert next(x for x in jan["orc"] if x["nome"] == "Livre")["plano"] == 200.0
    assert jan["renda"] == 4000.0
    assert _js(tmp_path, itens, "2027-06", None)["renda"] == 4000.0   # fora do horizonte: repete o último mês coberto
    assert sorted(map(tuple, dez["saidas"])) == [("2026-12-05", 10.0), ("2026-12-05", 70.0), ("2026-12-10", 300.0),
                                                 ("2026-12-16", 200.0), ("2027-01-16", 200.0), ("2027-02-16", 200.0)]


@sem_node
def test_orcamento_da_planilha_bate_com_o_da_pagina(tmp_path):
    d = dados_ficticios()
    ls = orcamento_mensal(d, HOJE, calcular(d, HOJE)["eventos"])
    assert [l["mes"] for l in ls][::3] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    for mes in ("2026-11", "2026-12"):
        py = {l["caixinha"]: l for l in ls if l["mes"] == mes}
        for x in _js(tmp_path, [], mes, None)["orc"]:
            assert (x["orc"], x["gasto"]) == (py[x["nome"]]["orcamento"], py[x["nome"]]["gasto"]), (mes, x["nome"])


def test_transferencia_propria_e_desconsiderada_ficam_fora():
    d = dados_ficticios()
    antes = orcamento_mensal(d, HOJE)
    b = d["transacao"][0]
    for i, k in enumerate(({"descricao": "Transferência entre contas próprias"}, {"ignorada": 1}, {"interna": 1},
                           {"descricao": "Pagamento de fatura"})):
        for v in (500.0, -500.0):
            d["transacao"].append({**b, "id_externo": f"z{i}{v}", "data": "2026-11-10", "valor": v, **k})
    assert orcamento_mensal(d, HOJE) == antes


def _com(compras, *novas):
    d = dados_ficticios()
    base = {**d["transacao"][0], "caixinha_id": "2"}
    for i, (dia, desc, v, *cx) in enumerate(novas):
        d["transacao"].append({**base, "id_externo": f"n{i}", "data": dia, "descricao": desc, "valor": v,
                               "caixinha_id": cx[0] if cx else "2"})
    d["compra"] = [{**_c(v, **k), "id": i, "nome": n} for i, n, v, k in compras]
    return d


def test_extrato_da_baixa_na_compra():
    d = _com([("t", "Tênis de corrida", 400.0, {}), ("g", "Geladeira", 1200.0, {"forma": "parcelado", "parcelas": 10}),
              ("m", "Mochila", 250.0, {}), ("v", "Viagem", 777.0, {})],
             ("2026-12-03", "LOJA ESPORTE", -399.0), ("2026-11-20", "LOJA ESPORTE", -400.0),     # a 2ª é anterior à lista
             ("2026-12-04", "MAGAZINE 1/10", -120.0, "1"), ("2026-12-04", "MOCHILA SHOP", -230.0, "1"))
    d["compra"][1]["caixinha"] = "Fixos"
    r = baixas(d, HOJE)
    assert {b["id"]: b["gravar"]["transacao_id"] for b in r["baixas"]} == {"t": "n0", "g": "n2", "m": "n3"}
    assert r["baixas"][0]["gravar"] == {"status": "comprada", "comprada_em": "2026-12-03", "transacao_id": "n0"}
    assert r["duvidas"] == []


def test_na_duvida_pergunta_em_vez_de_dar_baixa():
    tx = ("2026-12-03", "LOJA", -400.0)
    duas_tx = baixas(_com([("t", "Tênis", 400.0, {})], tx, ("2026-12-04", "OUTRA", -401.0)), HOJE)
    assert not duas_tx["baixas"] and len(duas_tx["duvidas"][0]["candidatas"]) == 2
    disputada = baixas(_com([("t", "Tênis", 400.0, {}), ("p", "Panela", 402.0, {})], tx), HOJE)
    assert not disputada["baixas"] and len(disputada["duvidas"]) == 2
    outra_cx = baixas(_com([("t", "Tênis", 400.0, {})], (*tx, "1")), HOJE)
    assert not outra_cx["baixas"] and len(outra_cx["duvidas"]) == 1
    negada = baixas(_com([("t", "Tênis", 400.0, {"descartadas": "n0"})], tx), HOJE)
    assert negada == {"baixas": [], "duvidas": []}
    ja_usada = baixas(_com([("t", "Tênis", 400.0, {}), ("a", "Antiga", 400.0, {"status": "comprada", "transacao_id": "n0"})], tx), HOJE)
    assert ja_usada == {"baixas": [], "duvidas": []}


def test_compra_nova_vai_e_volta_pela_planilha(tmp_path):
    d = dados_ficticios()
    l = nova_compra("Fone: 1500 : livre:parcelado:3:2027-01-10", d, HOJE)
    assert (l["id"], l["caixinha"], l["parcelas"]) == ("c20261205-1", "Livre", 3)
    assert nova_compra("Livro:50:Livre", {**d, "compra": [l]}, HOJE)["id"] == "c20261205-2"
    for ruim in ("Fone:1500", "Fone:0:Livre", "Fone:10:Nada", "Fone:10:Livre:parcelado", "Fone:10:Livre:debito:1:amanha"):
        with pytest.raises(ValueError):
            nova_compra(ruim, d, HOJE)
    d["compra"] = de_matriz("compra", [ABAS_USUARIO["compra"]] + para_celulas("compra", [l]))
    c = ler_compras(d["compra"])[0]
    assert (c["nome"], c["valor"], c["data"], c["criada_em"], c["status"]) == ("Fone", 1500.0, "2027-01-10", "2026-12-05", "planejada")
    assert ler_compras([{"nome": "x", "valor": "R$ 1.234,56"}, {"nome": "y", "valor": 5, "status": "cancelada"}, {}])[0]["valor"] == 1234.56
    html = gerar(d, HOJE)
    assert '"nome": "Fone"' in html and 'data-tab="compras"' in html and "cpform" not in html
    gravar(d, tmp_path)
    r = main(["compra-nova", "--dados", str(tmp_path), "--hoje", str(HOJE), "--compra", "Livro:50:Livre"])
    assert r["proxima_linha"] == 3 and r["acrescentar_linhas"][0][0] == "c20261205-2"
    assert len(main(["compras", "--dados", str(tmp_path), "--hoje", str(HOJE)])["compras"]) == 1
    assert len(main(["orcamento-mensal", "--dados", str(tmp_path), "--hoje", str(HOJE)])["linhas"]) == 21


def test_compra_sem_preco_aparece_mas_nao_da_baixa_sozinha():
    d = dados_ficticios()
    l = nova_compra("Mochila::Livre", d, HOJE)
    assert l["valor"] == "" and ler_compras([l])[0]["valor"] == 0
    r = baixas(_com([("m", "Mochila", "", {})], ("2026-12-04", "MOCHILA SHOP", -230.0), ("2026-12-04", "OUTRA", -5.0)), HOJE)
    assert not r["baixas"] and [c["transacao_id"] for c in r["duvidas"][0]["candidatas"]] == ["n0"]


def test_transacao_que_mudou_na_fonte_e_regravada(tmp_path):
    d = dados_ficticios()
    d["transacao"][3]["visto_primeira_vez"] = "2026-07-01"
    gravar(d, tmp_path)
    fonte = [dict(t) for t in d["transacao"]]
    assert alteradas(str(tmp_path), fonte) == []
    fonte[3] = {**fonte[3], "caixinha_id": "2", "visto_primeira_vez": "2026-12-05"}
    r = alteradas(str(tmp_path), fonte)
    assert [(x["linha"], x["mudou"]) for x in r] == [(5, ["caixinha_id"])]
    assert r[0]["celulas"][11] == "2" and r[0]["celulas"][13] == "'2026-07-01"
