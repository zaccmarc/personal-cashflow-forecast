"""Lista de compras e base sem digitação: baixa pelo extrato e orçamento por mês."""
import pytest
from forecast.compras import baixas, ler_compras, nova_compra, orcamento_mensal
from forecast.dashboard import gerar
from forecast.extracao_cli import alteradas
from forecast.pipeline import ABAS_USUARIO, de_matriz, para_celulas
from forecast.tools import main
from tests.fixtures import dados_ficticios, gravar, HOJE

def _c(valor, forma="debito", parcelas=1, data="2026-12-10", **k):
    return {"id": "a", "nome": "x", "valor": valor, "caixinha": "Livre", "forma": forma, "parcelas": parcelas, "data": data,
            "status": "planejada", "comprada_em": "", "transacao_id": "", "criada_em": "2026-12-01", **k}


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
    assert '"nome": "Fone"' in html and 'data-tab="compras"' in html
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
