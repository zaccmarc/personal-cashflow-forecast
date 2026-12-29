---
name: orquestrador-forecast
description: Orquestra o forecast de caixa pessoal de ponta a ponta (preparar, atualizar, responder, dashboard, avaliar). Use para "rodar tudo", "atualizar e me dizer quanto posso gastar" ou numa rotina agendada.
---

# Orquestrador do forecast

Esta skill só **decide a ordem e os pontos de parada**. O como de cada etapa está em `forecast-financeiro` (procedimento e comandos) e `definicoes-negocio` (decisões do usuário). Leia as duas antes de agir; a etapa 5 está na skill `gerar-artefatos-forecast`.

## Modos
Escolha pelo pedido; na dúvida, pergunte uma vez.

| Modo | Quando | Etapas |
|---|---|---|
| **preparar** | primeira vez ou algo faltando | 1 → 2 → 3 → onboarding (skill `onboarding-forecast`) |
| **atualizar** | dados com mais de 1 dia | 1 → 2 → 3 |
| **responder** | pergunta de gasto, saldo, "e se" | 1 → (2 → 3 se desatualizado) → 4 |
| **compras** | "quero comprar X", mudar ou riscar item da lista | 1 → (2 → 3 se desatualizado) → "Lista de compras" da skill `forecast-financeiro` → 5 |
| **mês a mês** | "com quanto termino o mês?", gasto que se repete, quanto guardar, "como estou neste mês?" | 1 → (2 → 3 se desatualizado) → "Mês a mês" da skill `forecast-financeiro` → 5 |
| **VR** | "mandei o extrato do VR", "quanto tenho no VR?", "quero configurar meu VR" | 1 → 2 → "VR" da skill `forecast-financeiro` (configurar: skill `onboarding-forecast`) → 5 |
| **dashboard** | pedido de painel ou rotina | 1 → 2 → 3 → 5 |
| **rotina** | execução agendada, sem ninguém na conversa | 1 → 2 → 3 → 4 (`posso-gastar`) → 6 → 7 |

## Etapas
1. **Pré-checagem.** Confirme: repositório clonado, conector do Google Sheets ligado, fonte de dados escolhida e acessível (AUVP, Meu Pluggy ou manual; `onboarding --fonte <nome>` mostra o que falta), id da planilha (`FORECAST_PLANILHA_ID` ou informado; **se o usuário não tem planilha, crie-a pelo conector do Google** conforme `docs/planilha.md`, entregue o link e só então siga), `python3 -m pytest -q tests` passando. Se algo faltar, diga o quê e **pare**; não improvise com outra fonte.
2. **Ler a planilha** para `dados/<aba>.json` (rotina "atualizar" da skill `forecast-financeiro`).
3. **Extrair e gravar o que é novo**: `extrair` (`--fonte pluggy --item <itemId>` para o Pluggy; na fonte manual não há extração: use as linhas que o usuário preencheu ou colou) → `append` só das linhas novas → releitura e conferência de contagem. Se a contagem não bater, **pare** e reporte; não grave por cima. Depois rode `compras` (dá baixa no que já foi comprado) e `orcamento-mensal`, e grave o resultado. Rode `meses` e leia os `avisos`: conta negativa no passado indica lançamento que a fonte não trouxe. Revise o plano do mês ("Revisar o plano conforme os gastos evoluem" em `docs/mes-a-mes.md`): quanto já foi para outras coisas, quanto resta e, na primeira atualização do mês, como o mês passado fechou.
4. **Calcular e responder**: comandos da tabela da skill, resposta na ordem dela (número, duas estimativas, definições e avisos).
5. **Dashboard e calculadora**: siga a skill `gerar-artefatos-forecast`. Gera os dois (tools `dashboard` e `calculadora`), confere e republica nos mesmos links, só como artifact **privado**.
6. **Guardar e avaliar**: `registrar-previsao` e, uma vez por semana, `avaliar` (erro médio e viés por método).
7. **Avisar** (só na rotina): mensagem curta com o teto por dia, semana e mês, o dia crítico, quanto resta do limite de outras coisas no mês e o que mudou desde a última rodada. Alerta destacado se o saldo previsto ficar abaixo da reserva em algum dia dos próximos 60. *Quando avisar e com que frequência é decisão do usuário; sem decisão gravada, sugira e não agende por conta própria.*

## Pontos de parada (sempre)
- Dado ausente, conector fora do ar, contagem que não bate ou teste falhando: pare, diga o que viu e o que falta.
- Premissa nova (natureza de caixinha, data de pagamento, reserva): uma pergunta curta com sugestão; grave só depois da resposta, em `decisao`/`premissa`.
- Nada de escrita no AUVP; nada de dado real no repositório; dashboard nunca público.
- VR: a extração é só manual. Sem extrato novo, diga a data do último e siga; não tente acessar o app do cartão. Regra de seção que falta é pergunta, nunca suposição.

## Relatório final de cada rodada
Uma mensagem com: o que rodou, linhas novas gravadas por aba, resposta pedida, avisos e o que depende do usuário decidir.
