# Visão mês a mês

Responde "com quanto eu termino cada mês?": até 6 meses reais (contando o atual) e os próximos 6 planejados, cada um do dia 1 ao último dia. A página abre no mês atual e mostra sempre 7 meses (o atual e os 6 seguintes); os anteriores e a média ficam recolhidos em "Ver os meses anteriores". É a aba **Mês a mês** do dashboard e o comando:

```
python3 -m forecast.tools meses --dados dados
```

Os dois usam a mesma conta (`forecast/meses.py`); a página só mostra. Ela fica no lugar da antiga aba Compras: a lista de compras agora aparece dentro dos meses e logo abaixo deles.

## Como cada mês é montado
- **Até hoje:** o que passou nas contas correntes. Transferência entre contas próprias se anula e fica fora. O saldo de abertura é o saldo do banco hoje menos tudo que passou desde então.
- **Depois de hoje:** contas e entradas que o motor reconhece como mensais, `recorrente_manual`, `evento_futuro`, a lista de compras (aba `compra`, itens com data e preço) e as regras `plano_gasto` e `plano_meta`.
- **Cartão:** a compra conta no mês em que a fatura é paga, nunca no dia da compra. Parcela que a fonte ainda não lançou ("3/10" sem as seguintes) continua até a última.
- **Grupos:** entrou, gastos e metas. Meta é o que sai de caixinha de natureza `quitacao` ou `poupanca`, `evento_futuro` com `"meta": true` e `plano_meta`.
- **Resultado:** positivo é "sobrou"; negativo é "usou do saldo anterior" (não quer dizer conta negativa; para isso veja o menor saldo do mês).

## Regras do plano (aba `decisao`)
| Tipo | `alvo` | `valor_json` | Para quê |
|---|---|---|---|
| `plano_gasto` | nome | `{"valor": 40, "dia_semana": "terca"}` | gasto que se repete e não é conta: feira, passeio, mesada, almoço de família |
| `plano_gasto` | nome | `{"valor": 250, "data": "2030-05-31", "teto": true}` | teto de gasto livre de um mês; nesse mês o botão "gasto livre" não soma de novo |
| `plano_meta` | nome | `{"regra": "sobra_zero", "dia": 31, "inicio": "2030-06"}` | quanto guardar por mês (uma só) |
| `plano_meta` | nome | `{"valor": 400, "dia": 5}` | depósito fixo, sem regra |
| `entrada_extra` | `id_externo` da transação | `{"nome": "13º salário"}` ou `{"nome": "Reembolso", "reembolso": true}` | separa a entrada que não é mensal; o reembolso abate dos gastos |
| `ignorar_recorrente` | trecho da descrição | `{}` | o motor achou um padrão que não vai se repetir (vale para todo o forecast) |
| `apelidos` | qualquer | `{"trecho da descrição": "Nome"}` | só muda o nome mostrado |

**Quando** (em `plano_gasto` e `plano_meta`): `data` (uma vez), `dia` (todo mês; 31 = último dia), `dia_semana` (toda semana) ou `dia_semana` com `semana` 1 a 4 ou `"ultima"`. `inicio` e `fim` são opcionais (`AAAA-MM` ou `AAAA-MM-DD`). `"forma": "cartao"` em `plano_gasto` faz sair na fatura.

**Regra da meta:** `sobra_zero` (guarda o que entrou menos o que saiu no mês), `maximo` (guarda tudo que não vai faltar em nenhum dia depois, com `folga` opcional) ou `fixo` com `valor`. `opcoes` (lista de valores) acrescenta botões na página para comparar.

Premissas: `plano_meses` (padrão 6) e `plano_livre_semanal_brl` (gasto livre por semana já somado ao plano; padrão 0).

## Conta ou plano?
- **Vai acontecer com certeza** (aluguel, condomínio, parcela de contrato): `recorrente_manual` ou `evento_futuro`. Entra em tudo, inclusive no "posso gastar". Se vem no cartão, `recorrente_manual` com `"forma": "cartao"`; se o extrato usa outro nome, `"texto": "trecho do extrato"`.
- **É uma escolha** (feira, passeio, quanto guardar): `plano_gasto` ou `plano_meta`. Entra só nesta visão, porque no "posso gastar" esse dinheiro já está no gasto variável habitual.

## Limites
- Vale o que está planejado. Gasto livre fora do plano só entra pelos botões, pela premissa ou por um `teto`; compare a coluna "Real" com a "Plano" antes de confiar nos meses futuros.
- Se a soma dos lançamentos deixar a conta negativa no passado, sai um aviso: provavelmente a fonte deixou de trazer algum lançamento. Confira no extrato do banco e, com o aval do usuário, acrescente a linha em `transacao` com `fonte = manual`.
- Fatura já fechada e ainda não paga (cartão que fecha num dia e vence em outro) não entra, nem aqui nem no resto do forecast; declare como `evento_futuro`.
