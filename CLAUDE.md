# personal-cashflow-forecast

Forecast de caixa pessoal. O Claude é o motor: roda o código, lê e grava a planilha pelo conector e responde. O procedimento completo está em `skills/forecast-financeiro/SKILL.md`; leia antes de agir.

Regras do repositório (público):
- Nenhum dado real aqui: sem transações, saldos, ids de planilha ou chaves. Testes só com dados fictícios (`tests/fixtures.py`).
- `dados/` e `dashboard*.html` ficam fora do git.
- Só leitura no AUVP (lista branca em `forecast/auvp.py`).
- Antes de abrir PR: `python3 -m pytest -q tests`.
