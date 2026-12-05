# personal-cashflow-forecast

Forecast rolante de caixa para finanças pessoais: extrai transações, normaliza, projeta saldo (diário/semanal, próximos 2 meses) e responde "quanto posso gastar por dia, semana e mês". Dados reais ficam numa planilha privada; este repositório só tem código e dados fictícios.

*EN: rolling personal cash-flow forecast. Extract → raw → normalize → derived → tools/dashboard. No real data in this repo; tests use synthetic data. Not financial advice.*

## Arquitetura
Veja [docs/arquitetura.md](docs/arquitetura.md). Camadas: extração, bruto (append-only), normalização, derivados (motor), armazenamento (planilha + SQLite em memória), tools e dashboard. Decisões do usuário (camada 5) ficam em tabela separada; simulação nunca grava.

## Rodar nos dados fictícios
```
python3 -m pytest -q tests
```

## Configuração
Variáveis de ambiente (sem valores no repositório): `AUVP_API_KEY`, `FORECAST_PLANILHA_ID`. Veja `.env.example`.

## Aviso
Ferramenta educacional; não é aconselhamento financeiro.
