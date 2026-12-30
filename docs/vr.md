# VR: cartão de benefício no forecast

A aba **VR** do dashboard acompanha o cartão de benefício (VR, VA, multibenefícios): quanto você tem para gastar, as saídas por mês e por semana em cada seção e as regras que **você** definiu.

## Leia antes: aqui a extração é só manual
- O cartão de benefício **não tem conexão automática** com este projeto. AUVP e Meu Pluggy não entram aqui. Alguém precisa baixar o extrato no app do cartão e entregar ao agente, sempre.
- O agente não entra no app, não pede senha e não guarda credencial do cartão.
- **Nada vem configurado.** As seções do cartão, onde cada uma pode ser usada, a recarga e a estratégia são regras de negócio de cada pessoa. O agente pergunta e grava; nunca supõe pelo nome da seção.
- O VR **não é dinheiro da conta**. Fica em aba própria (`vr_transacao`) e não entra no saldo, no "posso gastar", no gasto variável nem no mês a mês. Nunca grave movimento de VR em `transacao`.

## Configurar (uma vez por pessoa)
O onboarding (`python3 -m forecast.tools onboarding --dados dados`) lista o que falta. Uma pergunta por vez:
1. **Você tem um cartão de benefício e quer acompanhá-lo?** Se não: `vr_usa` = `nao` na aba `premissa`; a aba VR e as perguntas somem.
2. **Quais são as seções do cartão?** Uma linha `vr_secao` por seção.
3. **Onde cada seção pode ser usada?** (`uso`) É regra do cartão e da empresa: o usuário confere no app.
4. **Para que você quer usar cada uma?** (`estrategia`) É escolha dele.
5. **A recarga que entra num mês é para gastar em qual mês?** `vr_mes_recarga` = `seguinte` (a de dezembro é o dinheiro de janeiro; padrão) ou `mesmo`, na aba `premissa`.
6. **Em que dia recarrega?** (`recarga_dia`) Opcional: sem resposta, o código estima a próxima pelo intervalo entre as anteriores.
7. **Qual é a estratégia geral?** O que o VR deve cobrir no mês, para não sair da conta. Uma linha `vr_estrategia`.
8. **Há uma compra grande todo mês, como a do mercado?** Opcional: quanto separar e de qual seção sai. Uma linha `vr_separado` por seção.

### Formatos na aba `decisao`
| `tipo` | `alvo` | `valor_json` (exemplo fictício) |
|---|---|---|
| `vr_secao` | nome da seção | `{"uso": "restaurantes", "estrategia": "almoço nos dias de trabalho", "recarga_dia": 28}` |
| `vr_estrategia` | `geral` | `{"texto": "Cobrir o almoço e a feira do mês."}` |
| `vr_separado` | seção de onde sai | `{"valor": 300, "para": "mercado", "compras": []}` |

Todas as chaves de `vr_secao` são opcionais. O que ficar vazio aparece como "A definir" na aba e volta como pendência. Para mudar uma regra, marque a linha antiga `ativa = NAO` e crie outra.

## Atualizar (sugestão: uma vez por semana)
1. O usuário baixa no app **um extrato por seção** e entrega ao agente (no chat ou numa pasta do Drive que ele escolheu). Os períodos podem se sobrepor: reimportar não duplica.
2. O agente baixa o arquivo original e roda, com a data de hoje:
   ```
   python3 -m forecast.tools vr-importar --dados dados --extrato "Refeição=a.pdf" --extrato "Alimentação=b.pdf"
   ```
   O comando não grava nada: devolve as linhas novas e `proxima_linha`. Grave-as em `vr_transacao`, releia e confira a contagem.
3. `python3 -m forecast.tools vr --dados dados` traz o resumo, as pendências e os avisos. Republique o dashboard.

Mostre ao usuário os `avisos` e o que vier em `sumiram_do_extrato`: são linhas da planilha que o extrato do mesmo período não traz mais. Não apague sozinho.

## O que o extrato traz e o que não traz
O leitor atual entende o **extrato em PDF da BIZ**, um arquivo por seção. Ele traz data, tipo e valor. **Não traz** o lugar da compra, a hora nem o saldo. O nome da seção só aparece na linha da recarga; seção sem recarga no período (só com transferências, por exemplo) não é citada. Por isso:
- o usuário diz a seção de cada arquivo (o nome do arquivo ajuda); se a recarga for de outra seção, o comando para e avisa;
- não dá para saber o que foi comprado dentro de uma seção, nem separar corrida de mercado: o acompanhamento é por seção;
- a aba não mostra o saldo do app, e sim a recarga do mês menos as saídas;
- duas compras iguais no mesmo dia contam como duas.

Outro cartão? O leitor **para com erro** quando o texto não é conhecido, em vez de adivinhar. É preciso escrever um leitor em `forecast/vr.py` que devolva as mesmas colunas, com teste de dados fictícios. Precisa do `pdftotext` (poppler) ou do pacote `pypdf`.

## Como a aba calcula
Na aba, cada seção do cartão aparece como uma **caixinha**.
- **Quanto tenho para gastar** = recarga do mês menos saídas do mês, no total e por caixinha. Transferência entre caixinhas soma em uma e desconta da outra; não muda o total. O que sobrou de meses anteriores não entra.
- **Saída** = compra menos compra cancelada.
- **Mês** = com `vr_mes_recarga` = `seguinte`, a recarga de um mês do calendário é o dinheiro do mês seguinte. O mês do VR vai da primeira recarga até a véspera da primeira recarga do mês seguinte. Duas recargas no mesmo mês somam.
- **Mês sem recarga no extrato** (o começo do histórico): mostra só as saídas.
- **Saídas do mês** mostra só o mês em andamento, com o que resta em cada caixinha. Os anteriores ficam recolhidos em "Por semana" e completos no comando `vr`.
- **Semana** = segunda a domingo, numerada como WK 1 a 53 (padrão ISO). A semana da recarga aparece nos dois meses, cada um só com os seus dias, para a soma dar o total do mês.
- **Quanto posso gastar na semana** = o que restava na caixinha no começo da semana, dividido pelos dias até a próxima recarga, vezes os dias da semana. Gastou menos ou mais, as próximas semanas se ajustam. As futuras supõem que a semana atual vai até o limite dela.
- **Dinheiro separado** (`vr_separado`) = aparece num campo próprio dentro do mês (separado, já gasto e o que falta) e sai da conta antes do limite da semana, todo mês, até a regra ser desativada. O extrato não diz o que foi comprado: quando a compra acontecer, o usuário diz qual foi e o agente põe o `id_externo` dela em `compras`. Ela deixa de contar no limite da semana e desconta do separado; o que passar do valor separado reduz as outras semanas.
- **Quando uma caixinha passa da recarga**, a aba só mostra quanto passou. O que fazer é decisão do usuário; nada muda no forecast da conta sozinho.

## Privacidade
O extrato tem nome e documento, às vezes até no nome do arquivo. Não o copie para o repositório, para a planilha nem para o dashboard. O dashboard continua privado.
