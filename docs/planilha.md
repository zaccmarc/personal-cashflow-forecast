# A planilha (base de dados privada)

Uma planilha do Google por usuário, com **uma aba por tabela** e o cabeçalho na linha 1. Ela é a fonte da verdade; o repositório nunca guarda dados. A lista exata de abas e colunas sai do código:

```
python3 -m forecast.tools modelo-planilha
```

| Aba | Quem escreve | Conteúdo |
|---|---|---|
| `transacao`, `conta`, `categoria`, `caixinha`, `fatura`, `saldo_snapshot`, `raw_extracao` | o agente, só acrescentando linhas novas (extração do AUVP) | dado extraído; `saldo_snapshot` é histórico e só a linha mais recente de cada conta vale |
| `decisao` | o usuário, ou o agente depois de perguntar | decisões de negócio (tipos em `skills/forecast-financeiro/SKILL.md`; regras do plano mensal em `docs/mes-a-mes.md`); nunca apagar, marcar `ativa = NAO` |
| `premissa` | o usuário | `chave`, `valor`; só as chaves que mudam o padrão (padrões no comando acima) |
| `previsao` | o agente | previsões guardadas e, depois, o `realizado` para medir erro |
| `compra` | o agente, a pedido do usuário na conversa; a baixa vem do extrato | compras futuras e feitas; nunca apagar, marcar `status = cancelada` |
| `orcamento_mensal` | o agente, regravada a cada atualização | renda, orçamento, gasto e sobra por mês e caixinha |
| `vr_transacao` | o agente, a partir do extrato que o usuário baixou (`vr-importar`) | movimentos do cartão de benefício; nunca vão para `transacao` |
| `vr_saldo` | o agente, com o saldo que o usuário leu no app (`vr-saldo`) | histórico; vale a linha mais recente de cada seção |

Regras de gravação pelo conector: datas como texto com apóstrofo, células vazias como `""`, no máximo 1.000 linhas por aba (aumente antes de faltar), conferir a contagem depois de gravar.

Planilha criada antes da lista de compras: faltam as abas `compra` e `orcamento_mensal`. Crie só as que faltam, com o cabeçalho de `modelo-planilha`; o resto não muda. A visão mês a mês não pede aba nova: usa `decisao`, `compra` e `premissa`.

Planilha criada antes do VR: faltam as abas `vr_transacao` e `vr_saldo`. Só crie para quem usa VR; as regras de cada seção ficam em `decisao` (formatos em `docs/vr.md`).

Lançamento que a fonte deixou de trazer: acrescente em `transacao` com `fonte = manual`, `id_externo` único (sugestão: `falta-AAAAMMDD-n`) e o valor com sinal, depois de o usuário confirmar no extrato.

Para criar a planilha do zero, **o agente cria** pelo conector do Google (Drive ou Sheets), sem o usuário montar nada à mão: (1) rode `modelo-planilha` para obter as abas e os cabeçalhos; (2) crie uma planilha nova no Drive do usuário (nome sugerido: "Forecast financeiro (base de dados)"), uma aba por chave com o cabeçalho na linha 1; (3) confira com o usuário o nome e onde ela ficou, e entregue o link; (4) guarde o id em `FORECAST_PLANILHA_ID` (ou na instrução do projeto) para as próximas sessões; (5) siga o modo `preparar` do orquestrador. Se o conector do Google não estiver ligado, diga que falta e pare: sem ele o agente não grava, e o usuário só precisa ligá-lo, não criar a planilha.

Premissa `fonte_ativa` (auvp, pluggy ou manual): se a planilha tiver linhas de mais de uma fonte, só a ativa entra no cálculo; sem ela, tudo entra. Decisão `caixinha_transacao` (alvo = id da transação, `valor_json` = `{"caixinha": "Nome"}`): a caixinha que o usuário diz para uma transação; vale mais que `mapeamento_categoria`.
