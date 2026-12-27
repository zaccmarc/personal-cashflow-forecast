import json
from datetime import date
from forecast.decisoes import aplicar_mapeamento
from forecast.onboarding import MODELOS, linhas_modelo, linhas_parcelas, pendencias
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


def test_parcelas_viram_eventos_futuros_sem_gravar():
    r = linhas_parcelas("NOTEBOOK", 250.0, "2026-12-31", 4, ja_pagas=1)["decisao"]
    vals = [json.loads(l["valor_json"]) for l in r]
    assert [v["data"] for v in vals] == ["2027-01-31", "2027-02-28", "2027-03-31"]
    assert r[0]["alvo"].endswith("2/4") and r[2]["alvo"].endswith("4/4") and all(v["valor"] == -250.0 for v in vals)


def test_pendencias_perguntam_o_que_a_fonte_nao_entrega():
    d = dados_ficticios()
    ids = [p["id"] for p in pendencias(d, HOJE)]
    assert "entradas_extras" in ids                      # sem 13º, férias ou bônus declarados
    assert "parcelas_futuras" not in ids                 # a fixture já tem parcela futura no cartão
    d["transacao"] = [t for t in d["transacao"] if str(t["data"])[:10] <= HOJE.isoformat()]
    assert "parcelas_futuras" in [p["id"] for p in pendencias(d, HOJE)]


def test_entrada_extra_declarada_some_da_pergunta():
    d = dados_ficticios()
    d["decisao"].append({"id": "e1", "tipo": "evento_futuro", "alvo": "13o", "ativa": "SIM",
                         "valor_json": '{"data":"2026-12-26","valor":1980,"descricao":"13o"}'})
    assert "entradas_extras" not in [p["id"] for p in pendencias(d, HOJE)]


def test_tool_onboarding_parcelas():
    r = main(["onboarding", "--dados", "/nonexistent", "--parcelas", "TV:300:2026-12-20:3"])
    assert len(r["decisao"]) == 3 and r["nada_foi_gravado"]


def test_guia_da_fonte_pluggy_nao_vaza_valor(monkeypatch):
    monkeypatch.delenv("PLUGGY_CLIENT_ID", raising=False)
    monkeypatch.setenv("PLUGGY_CLIENT_SECRET", "segredo-que-nao-pode-aparecer")
    r = main(["onboarding", "--dados", "/nonexistent", "--fonte", "pluggy"])
    assert r["variaveis_definidas"] == {"PLUGGY_CLIENT_ID": False, "PLUGGY_CLIENT_SECRET": True}
    assert "segredo-que-nao-pode-aparecer" not in json.dumps(r) and len(r["etapas"]) >= 6
    assert "erro" in main(["onboarding", "--dados", "/nonexistent", "--fonte", "x"])


def test_pergunta_contas_irregulares_e_compras_so_enquanto_faltam():
    ids = lambda d: {p["id"] for p in pendencias(d, date(2026, 6, 30))}
    vazio = {"decisao": [], "compra": []}
    assert {"contas_irregulares", "compras"} <= ids(vazio)
    feito = {"decisao": [{"id": "d1", "tipo": "recorrente_manual", "alvo": "Água", "ativa": "SIM",
                          "valor_json": '{"descricao": "Água", "valor": -100, "dia": 15}'}],
             "compra": [{"id": "c1", "nome": "Tênis"}]}
    assert not {"contas_irregulares", "compras"} & ids(feito)


def test_frontmatter_das_skills_e_yaml_simples():
    """Dois-pontos seguido de espaço no meio da descrição quebra o YAML, e o agente não carrega a skill."""
    from pathlib import Path
    skills = list((Path(__file__).parent.parent / "skills").glob("*/SKILL.md"))
    assert skills
    for f in skills:
        campos = dict(l.split(": ", 1) for l in f.read_text(encoding="utf-8").split("---")[1].strip().splitlines())
        assert campos["name"] == f.parent.name and ": " not in campos["description"], f
