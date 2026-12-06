"""A calculadora (JavaScript) e a tool `cenario` (Python) precisam dar o mesmo resultado."""
import json, shutil, subprocess, pytest
from datetime import date
from forecast.dashboard import gerar_calculadora
from forecast.servico import calcular
from forecast.modelos import Compromisso
from tests.fixtures import dados_ficticios, HOJE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")

RUNNER = """
const fs=require('fs'),vm=require('vm');
const html=fs.readFileSync(process.argv[2],'utf8');
const src=html.split('<script>')[1].split('</script>')[0]+';globalThis.__t={calc,teto,saidas,dias};';
const el=()=>({style:{},insertAdjacentHTML(){},set textContent(v){},set innerHTML(v){},value:'',oninput:null});
const ctx={document:{getElementById:()=>el()},Date,Math,Number,Object,String,JSON,Infinity};
vm.createContext(ctx);vm.runInContext(src,ctx);
const {calc,teto,saidas,dias}=ctx.__t;
const out=[];for(const [d,forma,n,v] of JSON.parse(process.argv[3])){const o=saidas(d,forma,n);const b=calc('sem_variavel',o,v);
out.push({min:b.min,fim:b.fim,teto:teto(b.dep),eventos:o.map(([x,fr])=>[x,fr*v])})}
console.log(JSON.stringify(out));
"""


def _js(tmp_path, casos):
    (tmp_path / "c.html").write_text(gerar_calculadora(dados_ficticios(), HOJE))
    (tmp_path / "r.js").write_text(RUNNER)
    r = subprocess.run(["node", str(tmp_path / "r.js"), str(tmp_path / "c.html"), json.dumps(casos)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def test_calculadora_bate_com_o_cenario_em_python(tmp_path):
    dia = HOJE.replace(day=min(HOJE.day + 3, 28)).isoformat()
    casos = [[dia, "debito", 1, 300.0], [dia, "debito", 1, 4000.0], [dia, "cartao", 1, 600.0], [dia, "parcelado", 3, 900.0]]
    for caso, js in zip(casos, _js(tmp_path, casos)):
        extra = [Compromisso(date.fromisoformat(d), "teste", -round(val, 6), "cenario") for d, val in js["eventos"]]
        py = calcular(dados_ficticios(), HOJE, None, extra)
        assert js["min"] == pytest.approx(py["menor_saldo"]["valor"], abs=0.01), caso
        assert js["fim"] == pytest.approx(py["saldo_final"], abs=0.01), caso
        assert js["teto"] == pytest.approx(py["teto_sem_gasto_variavel"]["por_dia"], abs=0.01), caso
