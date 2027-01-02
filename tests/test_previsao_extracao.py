import json
from datetime import date, datetime, timezone
from forecast.previsao import linhas_previsao, avaliar, saldo_em, CAB
from forecast.servico import calcular, carregar_dir
from forecast.extracao_cli import extrair
from tests.fixtures import dados_ficticios, gravar, HOJE


def test_previsao_guarda_uma_linha_por_metodo_e_semana():
    r = calcular(dados_ficticios(), HOJE, serie=True)
    linhas = linhas_previsao(r, datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert len(linhas) == 3 * len(r["semanas"]) and len(linhas[0]) == len(CAB)
    assert {l[1] for l in linhas} == {"sem_variavel", "regra_de_tres", "media_longa"}
    assert all(l[8] == "" for l in linhas)      # realizado ainda vazio


def test_saldo_em_desfaz_o_movimento():
    d = dados_ficticios()
    assert saldo_em(d, date(2026, 12, 5), HOJE) == 5000.0
    # depois de 01/11: salário de 05/11 (+4000), aluguel de 10/11 (-1200) e assinatura de 20/11 (-40)
    assert saldo_em(d, date(2026, 11, 1), HOJE) == 5000.0 - (4000 - 1200 - 40)


def test_avaliar_mede_erro_e_vies():
    d = dados_ficticios()
    alvo = date(2026, 12, 1)
    real = saldo_em(d, alvo, HOJE)
    d["previsao"] = [{"gerada_em": "x", "metodo": "regra_de_tres", "data_alvo": alvo.isoformat(), "horizonte_dias": 7,
                      "saldo_projetado": real + 100, "realizado": ""},
                     {"gerada_em": "x", "metodo": "regra_de_tres", "data_alvo": "2027-01-01", "horizonte_dias": 7,
                      "saldo_projetado": 1, "realizado": ""}]
    r = avaliar(d, HOJE)
    assert r["avaliadas"] == 1 and r["por_metodo"]["regra_de_tres"] == {"n": 1, "erro_absoluto_medio": 100.0, "vies": 100.0}
    assert r["atualizar_coluna_realizado"] == [{"linha": 2, "realizado": real}]


class ClienteFalso:
    def __init__(self):
        self.chamadas = []

    def transacoes(self, de, ate, limite=100):
        return [{"id": 1, "data": "2026-12-01", "descricao": "Salário", "valor": 100, "conta": "Banco", "tags": []}]

    def ler(self, f, **a):
        self.chamadas.append(f)
        if f == "listar_contas":
            return {"contas": [{"idExterno": "b1", "nome": "Banco", "tipo": "BANK", "subtipo": "CHECKING_ACCOUNT", "saldo": 10.0},
                               {"idExterno": "c1", "nome": "Cartão", "tipo": "CREDIT", "subtipo": "CREDIT_CARD", "saldo": 5.0}]}
        if f == "listar_categorias":
            return {"categories": [{"category_id": 9, "description": "Geral"}]}
        if f == "listar_orcamentos":
            return {"orcamentos": {"resume": [{"id": 1, "name": "Fixos", "kind": "SPENDING", "goal": 10,
                                               "transactions": [{"id": 1}]}]}}
        if f == "listar_faturas":
            return {"faturas": [{"external_id": "f1", "due_date": "2026-12-23T00:00:00Z", "total_amount": "50",
                                 "status": "CLOSED", "paid_at": None, "close_date": None}]}
        raise AssertionError(f)


def test_extrair_duas_vezes_nao_duplica(tmp_path):
    c = ClienteFalso()
    r1 = extrair(str(tmp_path), 3, HOJE, cliente=c)
    assert r1["resumo"]["transacao"]["novas"] == 1 and r1["resumo"]["fatura"]["novas"] == 1
    assert set(c.chamadas) <= {"listar_contas", "listar_categorias", "listar_orcamentos", "listar_faturas"}   # só leitura
    # simula a planilha depois de gravar as linhas novas
    novas = json.loads((tmp_path / "novas.json").read_text())
    from forecast.pipeline import ABAS
    for aba in ("transacao", "conta", "categoria", "caixinha", "fatura"):
        (tmp_path / f"{aba}.json").write_text(json.dumps([ABAS[aba]] + [[str(x).lstrip("'") if isinstance(x, str) else x for x in l] for l in novas[aba]]))
    r2 = extrair(str(tmp_path), 3, HOJE, cliente=ClienteFalso())
    assert all(r2["resumo"][a]["novas"] == 0 for a in ("transacao", "conta", "categoria", "caixinha", "fatura"))
    assert r2["resumo"]["saldo_snapshot"]["novas"] == 2     # snapshot é sempre uma linha nova por conta


def test_janela_de_mais_de_12_meses(tmp_path):
    r = extrair(str(tmp_path), 25, HOJE, cliente=ClienteFalso())
    m = HOJE.year * 12 + HOJE.month - 1 - 25
    assert r["janela"][0] == f"{m // 12}-{m % 12 + 1:02d}-01"
