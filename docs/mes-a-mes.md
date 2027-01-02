# Visão mês a mês

Responde "com quanto eu termino cada mês?": até 6 meses reais (contando o atual) e os próximos 6 planejados, cada um do dia 1 ao último dia. A página abre no mês atual e mostra sempre 7 meses (o atual e os 6 seguintes); os anteriores e a média ficam recolhidos em "Ver os meses anteriores". É a aba **Compras** do dashboard e o comando:

```
python3 -m forecast.tools meses --dados dados
```

Os dois usam a mesma conta (`forecast/meses.py`); a página só mostra. A lista de compras aparece dentro dos meses e logo abaixo deles, e a página termina com um resumo e uma recomendação.

**A aba Forecasting segue o mesmo plano.** O calendário, a linha, a cascata, os cartões do topo e a lista de entradas e saídas abrem em "seguindo o plano", com o saldo de cada dia igual ao da aba Compras (`dia_a_dia` em `forecast/meses.py`, ligado por `ligar_plano` em `forecast/dashboard.py`). As médias de 90 e 180 dias continuam como teste do ritmo antigo. Com plano, o teto recomendado sai da página, porque não conhece a lista de compras; ele continua no comando `posso-gastar` e na calculadora. Os botões da aba Compras só comparam e não mudam a aba Forecasting. Sem regra de plano nem compra planejada, a aba Forecasting fica como antes.

## Como cada mês é montado
- **Até hoje:** o que passou nas contas correntes. Transferência entre contas próprias se anula e fica fora. O saldo de abertura é o saldo do banco hoje menos tudo que passou desde então.
- **Depois de hoje:** contas e entradas que o motor reconhece como mensais, `recorrente_manual`, `evento_futuro`, a lista de compras (aba `compra`, itens com data e preço) e as regras `plano_gasto` e `plano_meta`.
- **Vencido e ainda fora do extrato:** `recorrente_manual`, `evento_futuro` e `plano_gasto` de uma vez por mês que venceram há até 3 dias, e compra `comprada` há até 3 dias, sem lançamento parecido, seguem como a pagar amanhã (os dois primeiros com aviso). Depois disso, o motor entende que já estão no saldo; se não foram pagos, mude a data.
- **Cartão:** a compra conta no mês em que a fatura é paga, nunca no dia da compra. Parcela que a fonte ainda não lançou ("3/10" sem as seguintes) continua até a última.
- **Grupos:** entrou, gastos e metas. Meta é o que sai de caixinha de natureza `quitacao` ou `poupanca`, `evento_futuro` com `"meta": true` e `plano_meta`.
- **Resultado:** positivo é "sobrou"; negativo é "usou do saldo anterior" (não quer dizer conta negativa; para isso veja o menor saldo do mês).

## Regras do plano (aba `decisao`)
| Tipo | `alvo` | `valor_json` | Para quê |
|---|---|---|---|
| `plano_gasto` | nome | `{"valor": 40, "dia_semana": "terca"}` | gasto que se repete e não é conta: feira, passeio, mesada, almoço de família |
| `plano_gasto` | nome | `{"valor": 250, "data": "2030-05-31", "teto": true}` | teto de gasto livre de um mês; nesse mês o botão "outras coisas" não soma de novo |
| `plano_meta` | nome | `{"regra": "sobra_zero", "dia": 31, "inicio": "2030-06"}` | quanto guardar por mês (uma só) |
| `plano_meta` | nome | `{"valor": 400, "dia": 5}` | depósito fixo, sem regra |
| `entrada_extra` | `id_externo` da transação | `{"nome": "13º salário"}` ou `{"nome": "Reembolso", "reembolso": true}` | separa a entrada que não é mensal; o reembolso abate dos gastos |
| `ignorar_recorrente` | trecho da descrição | `{}` | o motor achou um padrão que não vai se repetir (vale para todo o forecast) |
| `apelidos` | qualquer | `{"trecho da descrição": "Nome"}` | só muda o nome mostrado |

**Quando** (em `plano_gasto` e `plano_meta`): `data` (uma vez), `dia` (todo mês; 31 = último dia), `dia_semana` (toda semana) ou `dia_semana` com `semana` 1 a 4 ou `"ultima"`. `inicio` e `fim` são opcionais (`AAAA-MM` ou `AAAA-MM-DD`). `"forma": "cartao"` em `plano_gasto` faz sair na fatura.

**Regra da meta:** `sobra_zero` (guarda o que entrou menos o que saiu no mês), `maximo` (guarda tudo que não vai faltar em nenhum dia depois, com `folga` opcional) ou `fixo` com `valor`. `opcoes` (lista de valores) acrescenta botões na página para comparar.

Premissas: `plano_meses` (padrão 6) e `plano_livre_mensal_brl` (outras coisas fora do plano, por mês, já somadas ao plano; padrão 0) e `plano_livre_inicio` (`AAAA-MM`, primeiro mês em que esse limite vale; vazio = já vale no mês atual). Ao gravar o limite no meio de um mês, use o mês seguinte como início, a menos que o usuário peça para valer já.

## Resumo e recomendação
Fecha a página e vem em `estrategia` no comando `meses`. É montado pelo código para cada combinação de botões, nunca escrito à mão:
- se as compras da lista cabem e qual é o dia mais apertado;
- se as datas importam: o que aconteceria comprando tudo agora;
- quanto vai para metas até o fim do plano;
- quanto dá para gastar com outras coisas: o total do mês e o limite até a véspera de cada entrada grande. O ritmo é igual por dia, reduzido quando faltaria dinheiro antes da entrada;
- o que fazer se não couber, e um alerta quando o plano gasta bem menos que a média dos meses reais.

É uma leitura das contas, não aconselhamento financeiro. Ao responder, use essas frases e não prometa folga que elas não mostram.

## Revisar o plano conforme os gastos evoluem
A cada atualização o plano é refeito com o que aconteceu: o passado vira real, e o limite do mês em andamento passa a ser o que resta dele. A página mostra isso em "Janeiro até agora" (usado, limite, quanto resta até cada data e a lista do que foi contado) e lembra como o mês passado fechou. No comando `meses`: `estrategia.mes_atual`, `outras_coisas_deste_mes` e `mes_passado`.

**O que conta como "outras coisas":** todo gasto do mês, na conta e no cartão, pela data do gasto, menos:
- contas reconhecidas ou declaradas, parcelas a partir da 2ª, pagamento de fatura, transferência entre contas próprias e o que sai de caixinha de meta;
- compras da lista com baixa e `evento_futuro`;
- `plano_gasto`: o lançamento é reconhecido pelo nome (ou por `"texto": "trecho do extrato"`) e valor parecido, e só o que passar do planejado conta. Pago antes do dia, não sai de novo. Se o extrato não mostra o nome, o valor previsto até hoje é abatido e aparece em `nao_reconhecidos`;
- estornos e entradas marcadas como `reembolso`.

**Quando passa do limite**, o excesso sai nesta ordem: primeiro do que resta para outras coisas no mês; depois da meta (`sobra_zero` e `maximo` guardam menos; `fixo` não muda, e o resumo avisa se faltar). Compras com data, contas e metas com data marcada nunca mudam sozinhas: isso é decisão do usuário.

**O que o agente faz em cada atualização:**
1. Rode `compras` antes (sem a baixa, a compra conta duas vezes: como gasto e como plano) e depois `meses`.
2. Leia `itens` e `nao_reconhecidos`. Se algo ali era planejado, pergunte uma vez e grave o `texto` na regra ou a baixa na compra.
3. Diga quanto foi usado, quanto resta até a próxima data e, se passou, de onde o excesso saiu.
4. Na primeira atualização do mês, compare o mês passado (`mes_passado` e o detalhe dele) com o plano. Se passou do limite, ou se um gasto planejado saiu diferente do previsto, sugira ajustar o limite ou a regra. Só mude depois da resposta: `ativa = NAO` na linha antiga e uma nova; premissa, altere o valor.

## Conta ou plano?
- **Vai acontecer com certeza** (aluguel, condomínio, parcela de contrato): `recorrente_manual` ou `evento_futuro`. Entra em tudo, inclusive no "posso gastar". Se vem no cartão, `recorrente_manual` com `"forma": "cartao"`; se o extrato usa outro nome, `"texto": "trecho do extrato"`.
- **É uma escolha** (feira, passeio, quanto guardar): `plano_gasto` ou `plano_meta`. Entra só nesta visão, porque no "posso gastar" esse dinheiro já está no gasto variável habitual.

## Limites
- Vale o que está planejado. Gasto fora do plano só entra pelos botões, pela premissa ou por um `teto`; compare a coluna "Real" com a "Plano" antes de confiar nos meses futuros.
- Se a soma dos lançamentos deixar a conta negativa no passado, sai um aviso: provavelmente a fonte deixou de trazer algum lançamento. Confira no extrato do banco e, com o aval do usuário, acrescente a linha em `transacao` com `fonte = manual`.
- Fatura já fechada e ainda não paga (cartão que fecha num dia e vence em outro) não entra, nem aqui nem no resto do forecast; declare como `evento_futuro`.
