# personal-cashflow-forecast

Forecast de caixa pessoal. O Claude é o motor: roda o código, lê e grava a planilha pelo conector e responde. O procedimento completo está em `skills/forecast-financeiro/SKILL.md`; leia antes de agir.

## Como configurar e operar (leia nesta ordem)
1. `skills/orquestrador-forecast/SKILL.md`: a ordem das etapas e os pontos de parada. Comece pelo modo **preparar**.
2. `docs/prompt-conexao.md`: o prompt que o usuário cola ao plugar a ferramenta (conectores, id da planilha, regras).
3. `docs/planilha.md` e `python3 -m forecast.tools modelo-planilha`: as abas e colunas da planilha, e como criá-la.
4. `skills/onboarding-forecast/SKILL.md`: entrevista de configuração (premissas, caixinhas, mapeamento de categorias); rode na primeira vez e quando `python3 -m forecast.tools onboarding --dados dados` listar pendências.
5. `skills/forecast-financeiro/SKILL.md` (procedimento, comandos e lista de compras), `skills/gerar-artefatos-forecast/SKILL.md` (dashboard e calculadora) e `skills/definicoes-negocio/SKILL.md` (decisões do usuário).
6. `docs/mes-a-mes.md`: a visão mês a mês (comando `meses` e aba do dashboard) e as regras do plano (`plano_gasto`, `plano_meta`).
7. `docs/vr.md`: cartão de benefício (VR). Extração **só manual** (o usuário baixa o extrato), fora do saldo da conta; seções, usos e estratégia são regras que cada pessoa configura no onboarding.
8. Variáveis: `.env.example` (`AUVP_API_KEY` ou `PLUGGY_CLIENT_ID`/`PLUGGY_CLIENT_SECRET`, e `FORECAST_PLANILHA_ID`). Arquitetura: `docs/arquitetura.md`.
9. Para rodar em outro agente (por exemplo o Codex): `docs/prompt-portar-para-codex.md`.
Fonte de dados (uma por planilha; premissa `fonte_ativa` quando houver linhas de mais de uma): **AUVP** (`AUVP_API_KEY`), **Meu Pluggy** (`PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET`, itemId do banco; veja `python3 -m forecast.tools onboarding --fonte pluggy`) ou **manual** (sem conta em nenhum dos dois: `onboarding --fonte manual`). No Pluggy a caixinha vem sempre do usuário (aba Transações do dashboard ou `onboarding --caixinha-transacao`).
Se algo faltar (conector, id, planilha, credencial), diga o quê e pare; não improvise outra fonte.

Regras do repositório (público):
- Nenhum dado real aqui: sem transações, saldos, ids de planilha ou chaves. Testes só com dados fictícios (`tests/fixtures.py`).
- `dados/` e `dashboard*.html` ficam fora do git.
- Só leitura no AUVP (lista branca em `forecast/auvp.py`) e no Pluggy (lista branca em `forecast/fontes/pluggy.py`).
- Antes de abrir PR: `python3 -m pytest -q tests`.
