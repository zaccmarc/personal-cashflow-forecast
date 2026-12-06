---
name: onboarding-forecast
description: Configura o forecast para um usuário novo (ou refaz a configuração): entrevista curta que grava as premissas e as regras de negócio dele na planilha. Use na primeira vez, quando faltarem caixinhas ou premissas, ou quando o usuário pedir "configurar".
---

# Onboarding do agente

Objetivo: levar o usuário de "ferramenta instalada" a "forecast com as regras dele", sem decidir nada por ele. O resultado é o **contexto do usuário**: premissas, significado das caixinhas e mapeamento de categorias, gravados na planilha privada (abas `premissa` e `decisao`). Funciona para qualquer fonte de dados e para qualquer agente (Claude ou Codex). Nada disto vai para o repositório.

## Quando rodar
- Primeira vez (planilha criada, conectores ligados, dados extraídos). O orquestrador chama esta skill no fim do modo **preparar**.
- Sempre que `python3 -m forecast.tools onboarding --dados dados` listar pendências e o usuário quiser resolvê-las.
- Se o usuário mudar de fonte de dados ou de rotina financeira.

Pré-requisito: já existir saldo e pelo menos algumas transações em `dados/` (rotina "atualizar"). Se a pendência `saldo` aparecer, pare e rode a extração.

## Como conduzir
1. Rode `python3 -m forecast.tools onboarding --dados dados` (só lê). Ele devolve as pendências na ordem em que vale perguntar.
2. **Uma pergunta por vez**, curta, com uma sugestão sua marcada como sugestão. Respeite o ritmo dele; ele pode pular qualquer item e voltar depois.
3. Grave cada resposta na hora, seguindo a skill `definicoes-negocio` (uma linha em `decisao` ou `premissa`, com nota da origem; nunca apague, marque `ativa = NAO` e crie outra).
4. Ao final, rode `onboarding` de novo, confirme que as pendências sumiram e mostre as **definições usadas** (o mesmo bloco que as respostas do forecast mostram).

## O que perguntar (na ordem das pendências)
| Pendência | O que perguntar | Onde grava |
|---|---|---|
| `premissa:*` | reserva mínima, dia de fechamento e de pagamento do cartão, janelas do gasto variável (mostre o padrão e peça confirmação) | aba `premissa` (`chave`, `valor`) |
| `caixinhas` (usuário sem caixinhas) | partir de um modelo da literatura ou montar as próprias | abas `caixinha` e `decisao` |
| `naturezas` | cada caixinha é fixa, variável, poupança, quitação ou fica fora do cálculo? | `decisao` tipo `significado_caixinha` |
| `mapeamento` | em que caixinha entra cada categoria que está sem caixinha (as mais frequentes primeiro) | `decisao` tipo `mapeamento_categoria`: `alvo` = categoria, `valor_json` = `{"caixinha": "Nome"}` |

Depois do que a ferramenta lista, pergunte sobre o que ela não vê: pagamentos planejados com data (`quitacao_plano`), saídas mensais irregulares que o detector não pega (`recorrente_manual`) e entradas esperadas (`evento_futuro`). Os formatos estão em `forecast-financeiro`.

## Modelos de caixinhas (ponto de partida, não verdade)
`python3 -m forecast.tools onboarding --dados dados --modelo 50-30-20` (ou `6-potes`) devolve as linhas prontas para `caixinha` e `decisao`, **sem gravar**. 50/30/20: Warren e Tyagi. Seis potes: T. Harv Eker. Os percentuais são os clássicos de cada método; apresente como sugestão, deixe o usuário ajustar nomes, percentuais e naturezas, e só então grave. Registre na nota que veio do modelo e que o usuário confirmou.

## Regras
- Não decida premissa de negócio por ele. Sugira, diga que é sugestão, grave só o que ele confirmar.
- Dado pessoal e financeiro dele fica só na planilha privada; não vai para o repositório, para logs públicos nem para PR.
- O onboarding só **acrescenta** decisões e premissas. Ele não muda o código, a extração nem o histórico, e sem nenhuma decisão nova o forecast se comporta como antes.
- Se algo falhar (conector fora, contagem de linhas que não bate), pare e diga o que viu.
