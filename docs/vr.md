# VR: cartão de benefício no forecast

A aba **VR** do dashboard acompanha o cartão de benefício (VR, VA, multibenefícios): quanto há em cada seção, quanto foi gasto entre uma recarga e a outra e as regras que **você** definiu.

## Leia antes: aqui a extração é só manual
- O cartão de benefício **não tem conexão automática** com este projeto. AUVP e Meu Pluggy não entram aqui. Alguém precisa baixar o extrato no app do cartão e entregar ao agente, sempre.
- O agente não entra no app, não pede senha e não guarda credencial do cartão.
- **Nada vem configurado.** As seções do cartão, onde cada uma pode ser usada, a recarga e a estratégia são regras de negócio de cada pessoa. O agente pergunta e grava; nunca supõe pelo nome da seção.
- O VR **não é dinheiro da conta**. Fica em abas próprias (`vr_transacao`, `vr_saldo`) e não entra no saldo, no "posso gastar", no gasto variável nem no mês a mês. Nunca grave movimento de VR em `transacao`.

## Configurar (uma vez por pessoa)
O onboarding (`python3 -m forecast.tools onboarding --dados dados`) lista o que falta. Uma pergunta por vez:
1. **Você tem um cartão de benefício e quer acompanhá-lo?** Se não: `vr_usa` = `nao` na aba `premissa`; a aba VR e as perguntas somem.
2. **Quais são as seções do cartão?** Uma linha `vr_secao` por seção.
3. **Onde cada seção pode ser usada?** (`uso`) É regra do cartão e da empresa: o usuário confere no app.
4. **Para que você quer usar cada uma?** (`estrategia`) É escolha dele.
5. **Quanto e em que dia recarrega?** Opcional: sem resposta, o código usa a última recarga do extrato e estima a próxima pelo intervalo entre as anteriores.
6. **Qual é a estratégia geral?** O que o VR deve cobrir no mês, para não sair da conta. Uma linha `vr_estrategia`.

### Formatos na aba `decisao`
| `tipo` | `alvo` | `valor_json` (exemplo fictício) |
|---|---|---|
| `vr_secao` | nome da seção | `{"uso": "restaurantes", "estrategia": "almoço nos dias de trabalho", "recarga_valor": 500, "recarga_dia": 28}` |
| `vr_estrategia` | `geral` | `{"texto": "Cobrir o almoço e a feira do mês."}` |

Todas as chaves de `vr_secao` são opcionais. O que ficar vazio aparece como "A definir" na aba e volta como pendência. Para mudar uma regra, marque a linha antiga `ativa = NAO` e crie outra.

## Atualizar (sugestão: uma vez por semana)
1. O usuário baixa no app **um extrato por seção** e entrega ao agente (no chat ou numa pasta do Drive que ele escolheu). Os períodos podem se sobrepor: reimportar não duplica.
2. O agente baixa o arquivo original e roda, com a data de hoje:
   ```
   python3 -m forecast.tools vr-importar --dados dados --extrato "Refeição=a.pdf" --extrato "Alimentação=b.pdf"
   ```
   O comando não grava nada: devolve as linhas novas e `proxima_linha`. Grave-as em `vr_transacao`, releia e confira a contagem.
3. O usuário diz o **saldo que o app mostra** em cada seção: `vr-saldo --saldo "Refeição=123,45"` devolve as linhas da aba `vr_saldo`.
4. `python3 -m forecast.tools vr --dados dados` traz o resumo, as pendências e os avisos. Republique o dashboard.

Mostre ao usuário os `avisos` e o que vier em `sumiram_do_extrato`: são linhas da planilha que o extrato do mesmo período não traz mais. Não apague sozinho.

## O que o extrato traz e o que não traz
O leitor atual entende o **extrato em PDF da BIZ**, um arquivo por seção. Ele traz data, tipo e valor. **Não traz** o lugar da compra, a hora nem o saldo. Por isso:
- não dá para separar mercado de transporte dentro da mesma seção;
- sem saldo informado, a aba mostra "Pelo menos R$ X": o menor saldo possível, já que uma seção não fica negativa;
- duas compras iguais no mesmo dia contam como duas.

Outro cartão? O leitor **para com erro** quando o texto não é conhecido, em vez de adivinhar. É preciso escrever um leitor em `forecast/vr.py` que devolva as mesmas colunas, com teste de dados fictícios. Precisa do `pdftotext` (poppler) ou do pacote `pypdf`.

## Como a aba calcula
- **Gasto** = compras menos compras canceladas. Transferência entre seções não é gasto.
- **Ciclo** = de uma recarga até a véspera da próxima. Se o extrato começa no meio, o primeiro ciclo aparece como parcial e não entra na média.
- **Por dia e por semana** = saldo dividido pelos dias até a próxima recarga.
- **Quando uma seção acaba**, a aba só avisa. O que fazer (transferir entre seções ou pagar da conta) é decisão do usuário; nada muda no forecast da conta sozinho.

## Privacidade
O extrato tem nome e documento, às vezes até no nome do arquivo. Não o copie para o repositório, para a planilha nem para o dashboard. O dashboard continua privado.
