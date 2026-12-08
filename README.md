# personal-cashflow-forecast

Forecast rolante de caixa para finanças pessoais, feito para o **Claude rodar como motor**: o código extrai do AUVP ou do Meu Pluggy (só leitura; ou você preenche à mão, sem nenhum dos dois), guarda tudo numa planilha privada do Google, calcula e responde "quanto posso gastar por dia, semana e mês" nos próximos 2 meses.

*EN: a rolling personal cash-flow forecast designed to be run by Claude as the engine. It reads a finance aggregator, stores everything in a private Google Sheet, and answers "how much can I spend per day/week/month over the next 2 months". Synthetic data only in this repo. Not financial advice.*

## O que ele responde
- **Posso gastar?** O teto por dia, semana e mês e o dia crítico, sem e com o gasto variável habitual.
- **Gasto variável, duas formas lado a lado:** regra de três (média diária da janela) e regressão linear (tendência semanal).
- **E se?** Simula um pagamento ou compra sem gravar nada.
- **Filtros** por conta, categoria, caixinha e tag, aplicados antes de qualquer cálculo.
- **Qualidade:** cada previsão é guardada e comparada com o realizado (erro médio e viés).
- **Decisões do usuário** (significado das caixinhas, reserva, pagamentos planejados) ficam numa aba própria e entram no cálculo na leitura.

## Como funciona
```
AUVP / Pluggy / manual ─▶ extrair ─▶ bruto (hash) ─▶ normalizar ─▶ planilha (fonte da verdade)
                                                     │ lida pelo conector
                                                     ▼
                         tools (JSON) ◀─ motor ◀─ cópia de trabalho ─▶ dashboard
```
Quem lê e escreve a planilha é o Claude, pelo conector do Google Sheets. O procedimento está em [skills/forecast-financeiro/SKILL.md](skills/forecast-financeiro/SKILL.md); a arquitetura, em [docs/arquitetura.md](docs/arquitetura.md).

## Usar
1. Conecte o Google Drive e o Google Sheets ao Claude. Não precisa criar a planilha: o agente cria a base (uma aba por tabela, cabeçalhos em `forecast/pipeline.py`, `ABAS`) no seu Drive no modo `preparar`. Se você já tem uma, informe o id.
2. Escolha a fonte de dados (uma por planilha): **AUVP** (`AUVP_API_KEY`, de preferência chave só de leitura), **Meu Pluggy**, gratuito, para quem não tem AUVP (`PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET` e o itemId do banco; passo a passo em `python3 -m forecast.tools onboarding --fonte pluggy`) ou **manual** (sem conta em nenhum dos dois; `--fonte manual`). Com o Pluggy, a caixinha de cada transação é dita por você na aba Transações do dashboard.
3. Adicione `skills/orquestrador-forecast/`, `skills/gerar-artefatos-forecast/`, `skills/forecast-financeiro/` e `skills/definicoes-negocio/` como skills (o texto para colar está em [docs/prompt-conexao.md](docs/prompt-conexao.md)) e peça: *"atualize os dados e me diga quanto posso gastar"*.

Sem Claude, os comandos funcionam sobre arquivos exportados da planilha:
```
python3 -m forecast.tools posso-gastar --dados dados
python3 -m forecast.tools cenario --pagar 1500 --dia 2026-12-09 --dados dados
python3 -m forecast.dashboard --dados dados --saida dashboard.html
```

## Documentos
- [CLAUDE.md](CLAUDE.md) e [AGENTS.md](AGENTS.md): instruções para agentes.
- [docs/prompt-conexao.md](docs/prompt-conexao.md): prompt para plugar a ferramenta ao Claude.
- [docs/planilha.md](docs/planilha.md): abas e colunas da base de dados.
- [docs/prompt-portar-para-codex.md](docs/prompt-portar-para-codex.md): prompt para portar a operação para o Codex.
- [docs/arquitetura.md](docs/arquitetura.md): desenho do sistema.

## Desenvolver
```
python3 -m pytest -q tests     # dados 100% fictícios
```
Variáveis: veja `.env.example`. Nenhum dado real entra no repositório.

## Limites conhecidos
- O histórico do AUVP tem cerca de 2 anos e o do Pluggy cerca de 12 meses; com menos de 6 meses na planilha, recorrentes e regressão ficam fracos (o agente avisa).
- A fatura do cartão conta só o que o banco já lançou; o resto entra como gasto variável no dia da compra.
- Pagamentos planejados sem data não entram no cálculo; use o cenário.
- Ferramenta educacional, não é aconselhamento financeiro.

Licença MIT.
