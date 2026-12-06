from forecast.decisoes import aplicar_mapeamento
from forecast.onboarding import MODELOS, linhas_modelo, pendencias
from forecast.tools import main
from tests.fixtures import dados_ficticios, HOJE


def test_sem_decisao_de_mapeamento_nada_muda():
    d = dados_ficticios()
    assert aplicar_mapeamento(d) is d


def test_mapeamento_preenche_so_transacao_sem_caixinha():
    d = dados_ficticios()
    d["transacao"][0]["caixinha_id"] = ""            # categoria 9, sem caixinha
    ja_tinha = next(t for t in d["transacao"] if t["caixinha_id"] == "2")
    d["decisao"].append({"id": "m1", "tipo": "mapeamento_categoria", "alvo": "Geral", "ativa": "SIM",
                         "valor_json": '{"caixinha":"Fixos"}'})
    r = aplicar_mapeamento(d)
    assert r["transacao"][0]["caixinha_id"] == "1"
    assert next(t for t in r["transacao"] if t["id_externo"] == ja_tinha["id_externo"])["caixinha_id"] == "2"
    assert d["transacao"][0]["caixinha_id"] == ""    # entrada original intacta


def test_modelos_somam_100_e_geram_linhas_sem_gravar():
    for nome, m in MODELOS.items():
        assert sum(p for _, p, _ in m["caixinhas"]) == 100, nome
    r = linhas_modelo("50-30-20")
    assert len(r["caixinha"]) == len(r["decisao"]) == 3 and "não confirmado" in r["decisao"][0]["nota"]


def test_pendencias_de_uma_conta_nova_sugerem_modelos_e_premissas():
    vazio = {k: [] for k in ("transacao", "conta", "saldo_snapshot", "caixinha", "categoria", "decisao", "premissa",
                             "fatura", "previsao")}
    ids = [p["id"] for p in pendencias(vazio, HOJE)]
    assert "saldo" in ids and "caixinhas" in ids and "premissa:cartao_dia_fechamento" in ids


def test_onboarding_da_planilha_configurada_nao_pede_o_que_ja_existe():
    ids = [p["id"] for p in pendencias(dados_ficticios(), HOJE)]
    assert "caixinhas" not in ids and "naturezas" not in ids and "premissa:cartao_dia_fechamento" not in ids


def test_tool_onboarding_com_modelo(tmp_path):
    assert main(["onboarding", "--dados", str(tmp_path), "--modelo", "6-potes"])["modelo"] == "6-potes"
    assert "erro" in main(["onboarding", "--dados", str(tmp_path), "--modelo", "x"])
