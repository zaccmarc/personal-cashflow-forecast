import pytest
from forecast.fontes.pluggy import ClientePluggy, normalizar_transacao, comparar


def _t(**k):
    base = {"id": "x1", "accountId": "c1", "amount": 50.0, "date": "2026-03-10T03:00:00.000Z", "type": "DEBIT",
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
