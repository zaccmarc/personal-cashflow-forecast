import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from datetime import date
from forecast.sintetico import historico_ficticio
from forecast.recorrentes import detectar_recorrentes, proximas_ocorrencias
from forecast.parcelas import parcelas_restantes
from forecast.projecao import projetar_saldo
from forecast.normalizacao import chave_descricao


def test_chave_ignora_numeros_e_parcela():
    assert chave_descricao("CURSO ONLINE 6/7") == chave_descricao("curso online 5/7")


def test_detecta_assinatura_e_academia_mas_nao_transferencia():
    nomes = {r.descricao for r in detectar_recorrentes(historico_ficticio())}
    assert "assinatura streaming" in nomes and "academia" in nomes
    assert not any("poupanca" in n for n in nomes)


def test_parcela_restante():
    p = parcelas_restantes(historico_ficticio(), date(2026, 11, 20))
    assert len(p) == 1 and p[0].data == date(2026, 12, 15) and p[0].valor == -250.0


def test_projecao_ate_fim_do_mes_com_salario_atrasado():
    h = historico_ficticio()
    hoje, fim = date(2026, 12, 1), date(2026, 12, 31)
    comp = proximas_ocorrencias(detectar_recorrentes(h), h, hoje, fim) + parcelas_restantes(h, hoje)
    sem_salario = projetar_saldo(1000.0, hoje, fim, comp)
    assert sem_salario.comprometido_total < 0
    assert sem_salario.menor_saldo == sem_salario.saldo_por_dia[fim]


from forecast.modelos import Transacao
from forecast.cartao import fatura_aberta
from forecast.caixa import projetar_mes


def _duas_entradas():
    t = []
    for mes in range(6, 12):
        t.append(Transacao(date(2026, mes, 14), "Transferência Recebida", 3000.0))
        t.append(Transacao(date(2026, mes, 29), "Transferência Recebida", 2700.0))
        for k in (1, 2, 3):  # gasto variável: mesma descrição, dias e valores que mudam
            t.append(Transacao(date(2026, mes, (mes * 7 * k) % 27 + 1), "Compra no débito via app", -20.0 - 17 * mes * k))
    return t


def test_duas_entradas_com_mesma_descricao_em_epocas_diferentes():
    rec = detectar_recorrentes(_duas_entradas(), sinal=+1)
    assert sorted((r.dia_tipico, r.valor_tipico) for r in rec) == [(14, 3000.0), (29, 2700.0)]
    assert detectar_recorrentes(_duas_entradas(), sinal=-1) == []


def test_fatura_aberta_soma_ciclo_e_paga_no_dia_escolhido():
    compras = [Transacao(date(2026, 11, 10), "loja", -100.0),   # ciclo anterior
               Transacao(date(2026, 11, 20), "loja", -200.0),
               Transacao(date(2026, 12, 3), "curso 2/5", -50.0),
               Transacao(date(2026, 12, 10), "curso 3/5", -50.0),  # parcela já lançada pelo banco
               Transacao(date(2027, 1, 10), "curso 4/5", -50.0)]
    f = fatura_aberta(compras, date(2026, 12, 5), dia_fechamento=14, dia_pagamento=16)
    assert f.data == date(2026, 12, 16) and f.valor == -300.0


def test_projecao_do_mes_com_entradas_e_fatura():
    cc = _duas_entradas()
    r = projetar_mes(1000.0, cc, [Transacao(date(2026, 11, 20), "loja", -500.0)], date(2026, 12, 5))
    assert [e["valor"] for e in r.entradas_esperadas] == [3000.0, 2700.0]
    assert r.saldo_fim == 1000.0 + 3000 + 2700 - 500


def test_entradas_avulsas_nao_escondem_salario_em_duas_parcelas():
    """13º (dias 18 e 26) e um pagamento adiantado (dia 22) emendam as épocas do mês; o salário continua previsto."""
    h = []
    for mes in range(6, 13):
        h.append(Transacao(date(2026, mes, 13 if mes == 11 else 15), "Transferência Recebida", 3000.0))
        h.append(Transacao(date(2026, mes, 22 if mes == 12 else 29), "Transferência Recebida", 2700.0))
    h += [Transacao(date(2026, 11, 26), "Transferência Recebida", 2780.0),
          Transacao(date(2026, 12, 18), "Transferência Recebida", 1900.0)]
    hoje = date(2026, 12, 23)
    rec = detectar_recorrentes(h, sinal=+1, ultimos_meses=6)
    assert sorted(r.valor_tipico for r in rec) == [2700.0, 3000.0]
    prox = proximas_ocorrencias(rec, h, hoje, date(2027, 1, 31))   # o adiantado de dezembro não se repete em 28/12
    assert [(c.data, c.valor) for c in prox] == [(date(2027, 1, 15), 3000.0), (date(2027, 1, 28), 2700.0)]
