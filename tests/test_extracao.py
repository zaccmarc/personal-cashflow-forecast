from datetime import date
from forecast.armazenamento import SqliteMemoria
from forecast.extrair import extrair_transacoes
from forecast.filtro import Filtro


class ClienteFalso:
    def transacoes(self, de, ate, limite=100):
        return [
            {"id": 1, "data": "2026-01-05", "descricao": "Salário", "valor": 1000, "conta": "c1", "tags": []},
            {"id": 2, "data": "2026-01-06", "descricao": "Mercado", "valor": -80, "conta": "c1",
             "categoriaId": "k1", "tags": ["t1"]},
        ]


def test_extrair_duas_vezes_nao_duplica():
    s = SqliteMemoria()
    r1 = extrair_transacoes(ClienteFalso(), s, date(2026, 1, 1), date(2026, 1, 31))
    r2 = extrair_transacoes(ClienteFalso(), s, date(2026, 1, 1), date(2026, 1, 31))
    assert (r1["novas"], r2["novas"], r2["atualizadas"]) == (2, 0, 2)
    assert len(s.transacoes()) == 2


def test_filtro_por_caixinha_categoria_tag():
    s = SqliteMemoria()
    extrair_transacoes(ClienteFalso(), s, date(2026, 1, 1), date(2026, 1, 31))
    t = s.transacoes()
    assert len(Filtro(contas={"c1"}).aplicar(t)) == 2
    assert len(Filtro(categorias={"k1"}, tags={"t1"}).aplicar(t)) == 1
    assert len(Filtro().aplicar(t)) == 2
