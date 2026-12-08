import pytest
from forecast.fontes.pluggy import ClientePluggy, normalizar_transacao, comparar


def _t(**k):
    base = {"id": "x1", "accountId": "c1", "category": "Test", "amount": 50.0, "date": "2026-03-10T03:00:00.000Z", "type": "DEBIT",
            "description": "Mercado", "categoryId": "0100", "status": "POSTED", "creditCardMetadata": None}
    return base | k


def test_sinal_pelo_tipo_e_data_curta():
    assert normalizar_transacao(_t())["valor"] == -50.0
    assert normalizar_transacao(_t(type="CREDIT", amount=80))["valor"] == 80.0
    assert normalizar_transacao(_t())["data"] == "2026-03-10"


def test_cartao_com_parcela_acrescenta_n_de_m_uma_vez():
    cm = {"installmentNumber": 3, "totalInstallments": 10, "billForecastDate": "2026-04"}
    l = normalizar_transacao(_t(description="Loja X", creditCardMetadata=cm))
    assert l["descricao"] == "Loja X 3/10" and l["mes_referencia"] == "2026-04"
    assert normalizar_transacao(_t(description="Loja X 3/10", creditCardMetadata=cm))["descricao"] == "Loja X 3/10"


def test_pendente_e_marcado_e_fonte_pluggy():
    l = normalizar_transacao(_t(status="PENDING"))
    assert l["tags"] == "pendente" and l["fonte"] == "pluggy"


def test_lista_branca_recusa_escrita_e_v1():
    c = ClientePluggy()
    for caminho in ("/connect_token", "/items", "/transactions?accountId=1", "/investments"):
        with pytest.raises(PermissionError):
            c.ler(caminho)


def test_paginacao_segue_next_relativo():
    class Falso(ClientePluggy):
        def __init__(self):
            super().__init__(); self.chamadas = []
        def ler(self, caminho):
            self.chamadas.append(caminho)
            return {"results": [{"id": 1}], "next": "?accountId=c1&page=2"} if len(self.chamadas) == 1 else {"results": [{"id": 2}]}
    from datetime import date
    f = Falso()
    assert len(f.transacoes("c1", date(2026, 1, 1), date(2026, 2, 1))) == 2
    assert f.chamadas[1] == "/v2/transactions?accountId=c1&page=2"


def test_comparar_conta_iguais_e_sobras():
    p = [{"data": "2026-03-01", "valor": -10}, {"data": "2026-03-02", "valor": -20}, {"data": "2025-01-01", "valor": -1}]
    a = [{"data": "2026-03-01", "valor": -10}, {"data": "2026-03-03", "valor": 5}]
    r = comparar(p, a, "2026-03-01", "2026-03-31")
    assert (r["iguais"], r["so_no_pluggy"], r["so_no_auvp"]) == (1, [("2026-03-02", -20.0)], [("2026-03-03", 5.0)])


def _bruto(valores):
    return {"contas": [{"id": "cp", "type": "BANK", "subtype": "CHECKING_ACCOUNT", "name": "Conta P", "balance": 123.0}],
            "transacoes": {"cp": [_t(id=f"p{i}", amount=abs(v), type="CREDIT" if v > 0 else "DEBIT", date=d + "T03:00:00.000Z",
                                    accountId="cp") for i, (d, v) in enumerate(valores)]}}


def test_dados_pluggy_herda_caixinha_interna_e_ignorar_por_par():
    from forecast.fontes.pluggy import dados_pluggy
    from tests.fixtures import dados_ficticios
    base = dados_ficticios()
    alvo = next(l for l in base["transacao"] if l["descricao"] == "ALUGUEL")
    alvo["interna"] = 1
    base["decisao"] = [{"id": "d1", "criada_em": "x", "tipo": "ignorar_transacao", "alvo": alvo["id_externo"],
                        "valor_json": "{}", "ativa": 1, "nota": ""}]
    out = dados_pluggy(base, _bruto([(alvo["data"], alvo["valor"]), ("2026-01-02", -7)]), "agora", parear_auvp=True)
    a, b = out["transacao"]
    assert (a["caixinha_id"], a["interna"], b["caixinha_id"]) == (alvo["caixinha_id"], 1, "")
    assert out["decisao"][0]["alvo"] == a["id_externo"]          # a decisão passa a apontar para o id do Pluggy
    assert out["saldo_snapshot"][0]["saldo"] == 123.0 and out["conta"][0]["tipo"] == "BANK"
    assert base["transacao"][0]["fonte"] == "x"                 # a base não é alterada


def test_dashboard_com_duas_fontes_embute_as_duas():
    import json, re
    from forecast.dashboard import gerar
    from tests.fixtures import dados_ficticios, HOJE
    html = gerar(dados_ficticios(), HOJE, dados_pluggy=dados_ficticios())
    raw = json.loads(re.search(r"const RAW=(\{.*?\});const FT=", html, re.S).group(1))
    assert set(raw["fontes"]) == {"auvp", "pluggy"} and raw["fontes"]["pluggy"]["saldo_caixa"] == 5000.0


def test_sem_parear_a_caixinha_so_vem_do_que_o_usuario_diz():
    from forecast.fontes.pluggy import dados_pluggy
    from tests.fixtures import dados_ficticios
    base = dados_ficticios()
    alvo = next(l for l in base["transacao"] if l["descricao"] == "ALUGUEL")
    bruto = _bruto([(alvo["data"], alvo["valor"]), ("2026-01-02", -7)])
    sem = dados_pluggy(base, bruto, "agora")
    assert [t["caixinha_id"] for t in sem["transacao"]] == ["", ""] and sem["categoria"][0]["nome"] == "Test"
    base["decisao"] = [{"id": "c1", "tipo": "caixinha_transacao", "alvo": "p1", "valor_json": '{"caixinha": "Livre"}', "ativa": "SIM"},
                       {"id": "c2", "tipo": "mapeamento_categoria", "alvo": "Test", "valor_json": '{"caixinha": "Fixos"}', "ativa": "SIM"}]
    com = dados_pluggy(base, bruto, "agora")
    # p1 pela decisão da transação (Livre = 2); p0 pela categoria (Fixos = 1); a da transação vale mais
    assert [t["caixinha_id"] for t in com["transacao"]] == ["1", "2"]


def test_lista_transacoes_traz_caixinha_e_categoria():
    from forecast.dashboard import lista_transacoes
    from tests.fixtures import dados_ficticios, HOJE
    r = lista_transacoes(dados_ficticios(), HOJE)
    aluguel = next(x for x in r["itens"] if x["descricao"] == "ALUGUEL")
    assert aluguel["caixinha"] == "Fixos" and r["caixinhas"] == ["Fixos", "Livre"] and r["total"] >= len(r["itens"])


def test_onboarding_linha_de_caixinha_por_transacao():
    from forecast.onboarding import linhas_caixinha_transacao
    l = linhas_caixinha_transacao("abc", "Conforto", "Mercado")["decisao"][0]
    assert (l["tipo"], l["alvo"], l["id"]) == ("caixinha_transacao", "abc", "cx-abc") and "Conforto" in l["valor_json"]


def test_extrair_pluggy_gera_linhas_novas_sem_duplicar(tmp_path):
    import json
    from datetime import date
    from forecast.extracao_cli import extrair

    class Falso:
        def contas(self, item):
            return [{"id": "cp", "type": "BANK", "subtype": "CHECKING_ACCOUNT", "name": "Conta", "balance": 10.0}]

        def transacoes(self, conta, de, ate):
            return [_t(id="a1", accountId="cp"), _t(id="a2", accountId="cp", type="CREDIT", amount=9)]

    r = extrair(str(tmp_path), 3, date(2026, 3, 20), cliente=Falso(), fonte="pluggy", itens=["i1"])
    assert r["resumo"]["transacao"]["novas"] == 2 and r["resumo"]["conta"]["novas"] == 1
    novas = json.loads((tmp_path / "novas.json").read_text())
    assert novas["transacao"][0][0] == "pluggy" and novas["saldo_snapshot"][0][2] == 10.0
    assert "erro" in extrair(str(tmp_path), 3, date(2026, 3, 20), fonte="pluggy", itens=[])
    assert "erro" in extrair(str(tmp_path), 3, date(2026, 3, 20), fonte="manual")


def test_fonte_ativa_filtra_para_nao_contar_duas_vezes():
    from forecast.decisoes import aplicar_fonte
    d = {"premissa": [{"chave": "fonte_ativa", "valor": "pluggy"}],
         "conta": [{"fonte": "auvp", "id_externo": "x"}, {"fonte": "pluggy", "id_externo": "y"}],
         "transacao": [{"fonte": "auvp", "id_externo": "1"}, {"fonte": "pluggy", "id_externo": "2"}],
         "saldo_snapshot": [{"conta_id_externo": "x"}, {"conta_id_externo": "y"}]}
    o = aplicar_fonte(d)
    assert [t["id_externo"] for t in o["transacao"]] == ["2"] and len(o["saldo_snapshot"]) == 1
    d["premissa"] = []
    assert aplicar_fonte(d) is d     # sem a premissa nada muda


def test_onboarding_pergunta_a_fonte_e_tem_guias():
    from datetime import date
    from forecast.onboarding import pendencias, guia_fonte, GUIAS_FONTE
    assert set(GUIAS_FONTE) >= {"auvp", "pluggy", "manual"}
    p = pendencias({"saldo_snapshot": [], "transacao": []}, date(2026, 3, 1))
    assert p[0]["id"] == "saldo" and "Meu Pluggy" in p[0]["fonte"]
    assert guia_fonte("manual")["variaveis_definidas"] == {}
    dois = {"saldo_snapshot": [{"x": 1}], "premissa": [], "transacao": [{"fonte": "auvp", "data": "2026-01-01"}, {"fonte": "pluggy", "data": "2026-01-02"}]}
    assert any(x["id"] == "fonte_ativa" for x in pendencias(dois, date(2026, 3, 1)))


def test_planilha_com_apostrofo_de_texto_e_lida_sem_ele():
    from forecast.pipeline import de_matriz
    l = de_matriz("saldo_snapshot", [["conta_id_externo", "extraido_em", "saldo"], ["c1", "'2026-12-06", 10]])
    assert l[0]["extraido_em"] == "2026-12-06" and l[0]["saldo"] == 10


def test_erro_http_do_pluggy_vira_mensagem_clara(monkeypatch):
    import urllib.error, urllib.request
    from forecast.fontes.pluggy import ClientePluggy

    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError, match="HTTP 400.*itemId"):
        ClientePluggy()._http("/accounts?itemId=x")
