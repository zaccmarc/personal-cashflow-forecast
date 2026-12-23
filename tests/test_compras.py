"""Aba Compras: o orçamento e o efeito no saldo (JavaScript) conferidos com o motor (Python)."""
import json, shutil, subprocess, pytest
from datetime import date
from forecast.dashboard import gerar, _resultado
from forecast.modelos import Compromisso
from forecast.servico import calcular
from tests.fixtures import dados_ficticios, HOJE

RUNNER = """
const fs=require('fs'),vm=require('vm');
const [html,D,itens,mes,renda]=[fs.readFileSync(process.argv[2],'utf8'),...process.argv.slice(3).map(x=>JSON.parse(x))];
const P=vm.runInNewContext(html.split('/*plano*/')[1].split('/*fim-plano*/')[0]+';PLANO');
const sim=html.slice(html.indexOf('(function(){const S0=D.serie'),html.indexOf('window.SIM='));
const saidas=vm.runInNewContext('var r;'+sim+'r=saidas})();r',{D});
console.log(JSON.stringify({orc:P.orcamento(itens,mes,renda,D),renda:P.renda(mes,D),saidas:P.saidas(itens,D.hoje,saidas)}));
"""


def _js(tmp_path, itens, mes, renda):
    d = dados_ficticios()
    r = json.loads(json.dumps(_resultado(d, HOJE), default=str))
    r["calendario"] = {}
    r["transacoes"]["itens"] = [t for t in r["transacoes"]["itens"] if t["data"] >= "2026-12"]
    (tmp_path / "d.html").write_text(gerar(d, HOJE))
    (tmp_path / "r.js").write_text(RUNNER)
    p = subprocess.run(["node", str(tmp_path / "r.js"), str(tmp_path / "d.html"),
                        *(json.dumps(x) for x in (r, itens, mes, renda))], capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def _c(valor, forma="debito", parcelas=1, data="2026-12-10", **k):
    return {"id": "a", "nome": "x", "valor": valor, "caixinha": "Livre", "forma": forma, "parcelas": parcelas, "data": data,
            "status": "planejada", "comprada_em": "", **k}


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
def test_orcamento_e_saidas_das_compras(tmp_path):
    itens = [_c(300.0), _c(600.0, "parcelado", 3), _c(999.0, data=""),                      # sem data não conta
             _c(50.0, status="comprada", comprada_em="2026-12-01"),                         # já está nas transações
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
    assert sorted(map(tuple, dez["saidas"])) == [("2026-12-05", 10.0), ("2026-12-05", 70.0), ("2026-12-10", 300.0),
                                                 ("2026-12-16", 200.0), ("2027-01-16", 200.0), ("2027-02-16", 200.0)]


def test_dashboard_tem_a_aba_compras_sem_itens_embutidos():
    html = gerar(dados_ficticios(), HOJE)
    assert 'data-tab="compras"' in html and 'id="tab-compras"' in html
