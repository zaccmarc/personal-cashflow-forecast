---
name: onboarding-forecast
description: Configura o forecast para um usuário novo (ou refaz a configuração) com uma entrevista curta que grava as premissas e as regras de negócio dele na planilha. Use na primeira vez, quando faltarem caixinhas ou premissas, ou quando o usuário pedir "configurar".
---

# Onboarding do agente

Objetivo: levar o usuário de "ferramenta instalada" a "forecast com as regras dele", sem decidir nada por ele. O resultado é o **contexto do usuário**: premissas, significado das caixinhas e mapeamento de categorias, gravados na planilha privada (abas `premissa` e `decisao`), mais as regras do VR, se ele tiver. Funciona para qualquer fonte de dados e para qualquer agente (Claude ou Codex). Nada disto vai para o repositório.

## Quando rodar
- Primeira vez (planilha criada, conectores ligados, dados extraídos). O orquestrador chama esta skill no fim do modo **preparar**.
- Sempre que `python3 -m forecast.tools onboarding --dados dados` listar pendências e o usuário quiser resolvê-las.
- Se o usuário mudar de fonte de dados ou de rotina financeira.

Pré-requisito: já existir saldo e pelo menos algumas transações em `dados/` (rotina "atualizar"). Se a pendência `saldo` aparecer, pare e rode a extração.

## Como conduzir
1. Rode `python3 -m forecast.tools onboarding --dados dados` (só lê). Ele devolve as pendências na ordem em que vale perguntar.
2. **Uma pergunta por vez**, curta, com uma sugestão sua marcada como sugestão. Respeite o ritmo dele; ele pode pular qualquer item e voltar depois.
3. Grave cada resposta na hora, seguindo a skill `definicoes-negocio` (uma linha em `decisao` ou `premissa`, com nota da origem; nunca apague, marque `ativa = NAO` e crie outra).
4. Ao final, rode `onboarding` de novo, confirme que só restam as que ele pulou ou não tem e mostre as **definições usadas** (o mesmo bloco que as respostas do forecast mostram). Feche com `meses`: mostre com quanto cada mês termina e pergunte se os gastos planejados parecem com os meses reais.

## O que perguntar (na ordem das pendências)
| Pendência | O que perguntar | Onde grava |
|---|---|---|
| `premissa:*` | reserva mínima, dia de fechamento e de pagamento do cartão, janelas do gasto variável (mostre o padrão e peça confirmação) | aba `premissa` (`chave`, `valor`) |
| `caixinhas` (usuário sem caixinhas) | partir de um modelo da literatura ou montar as próprias | abas `caixinha` e `decisao` |
| `naturezas` | cada caixinha é fixa, variável, poupança, quitação ou fica fora do cálculo? | `decisao` tipo `significado_caixinha` |
| `mapeamento` | em que caixinha entra cada categoria que está sem caixinha (as mais frequentes primeiro) | `decisao` tipo `mapeamento_categoria`: `alvo` = categoria, `valor_json` = `{"caixinha": "Nome"}` |
| `entradas_extras` | tem entradas não mensais (13º, férias, PLR, bônus, restituição)? valor e data. Se não souber o líquido, estime com as tabelas vigentes de INSS e IRRF, cite a fonte e registre "estimativa" na nota | `decisao` tipo `evento_futuro` (valor positivo) |
| `parcelas_futuras` | a fonte não traz as parcelas que ainda vão cair no cartão: quais compras parceladas estão em andamento? (descrição, valor, data da próxima, quantas faltam). `onboarding --parcelas 'DESC:VALOR:AAAA-MM-DD:N[:JA_PAGAS]'` devolve as linhas, sem gravar | `decisao` tipo `evento_futuro`, uma linha por parcela |
| `recorrentes_cartao` | pouco histórico de cartão para achar o que se repete: quais assinaturas e cobranças fixas estão no cartão? (descrição, valor, dia) | `decisao` tipo `recorrente_manual` com `"forma": "cartao"` e o dia da cobrança (sai na fatura) |
| `contas_irregulares` | quais contas de boleto ou Pix mudam de valor, nome ou dia (água, luz, transporte, doações)? O detector não as acha, e sem elas o "posso gastar" fica alto demais | `decisao` tipo `recorrente_manual`, uma linha por conta |
| `gastos_planejados` | o que você gasta por escolha toda semana ou todo mês (feira, passeio, mesada, almoço de família)? valor e quando. E até quanto quer deixar por mês para outras coisas, fora do plano? | `decisao` tipo `plano_gasto`, uma linha por gasto; o limite vai em `premissa` (`plano_livre_mensal_brl` e `plano_livre_inicio`, o mês em que começa a valer). Formatos em `docs/mes-a-mes.md` |
| `meta_mensal` | quer guardar algo por mês? para quê, a partir de quando e quanto: um valor fixo, o que sobrar ou o máximo sem faltar | `decisao` tipo `plano_meta` (uma só com `regra`) |
| `compras` | já tem compras em mente? Basta o nome. Explique que, daqui em diante, é só falar "quero comprar X" | aba `compra` (comando `compra-nova`; skill `forecast-financeiro`, "Lista de compras") |
| `vr` | tem cartão de benefício (VR, VA) e quer acompanhá-lo? Avise que a extração é só manual. Se não tiver, grave `vr_usa` = `nao` | `premissa` ou `decisao` |
| `vr_secoes` | seção por seção: onde pode ser usada, para que ele quer usar, o saldo que o app mostra, o extrato que falta | `decisao` tipo `vr_secao`; abas `vr_saldo` e `vr_transacao` |
| `vr_categorias` | em que categorias quer acompanhar o VR e a regra de cada uma: seções, parte da recarga, faixa de valor, compra grande do mês a separar. Sugira a partir dos valores do extrato e marque `a_confirmar` | `decisao` tipo `vr_categoria` |
| `vr_estrategia` | o que o VR deve cobrir no mês | `decisao` tipo `vr_estrategia` |

Se o usuário disser que não tem nada em uma delas, siga em frente: a pendência continua na lista, mas não bloqueia. As que vão de `entradas_extras` a `compras` são perguntas ao usuário porque nenhuma fonte entrega o dado pronto (o Open Finance, por exemplo, pode não trazer parcelas futuras nem o 13º). O 13º, em particular, depende de data de efetivação, salário bruto e do que já foi pago; peça o que ele souber e deixe claro o que é estimativa.

Depois do que a ferramenta lista, pergunte sobre o que ela não vê: pagamentos planejados com data (`quitacao_plano`), saídas mensais irregulares que o detector não pega (`recorrente_manual`) e entradas esperadas (`evento_futuro`). Os formatos estão em `forecast-financeiro`.

## VR (cartão de benefício)
Leia `docs/vr.md`. Diga logo no começo: **aqui a extração é manual**, o usuário baixa o extrato de cada seção no app e envia; o agente não acessa o app nem pede senha. Depois pergunte, uma coisa por vez, quais são as seções, onde cada uma pode ser usada, para que ele quer usá-la, em que categorias acompanhar os gastos e a estratégia geral. Não preencha nada pelo nome da seção nem copie regras de outra pessoa: o que ele não souber fica "A definir". O VR nunca entra no saldo da conta.

## Conectar outra fonte de dados (Meu Pluggy)
Quando o usuário quiser usar o Open Finance em vez do AUVP (ou ao lado dele), rode `python3 -m forecast.tools onboarding --dados dados --fonte pluggy`: devolve as etapas (conta pessoal e bancos, conta de desenvolvedor com 2FA, credenciais, variáveis de ambiente, sessão nova, teste, revogação) e diz se `PLUGGY_CLIENT_ID` e `PLUGGY_CLIENT_SECRET` já estão definidas, sem mostrar o valor.
Conduza **uma etapa por vez**, espere o usuário dizer que terminou e, se ele mandar um print, ajude sem pedir que cole segredo, QR code ou código de 2FA. As variáveis só aparecem em sessão nova. A fonte padrão continua sendo o AUVP; só troque depois do teste de leitura e da comparação, com a confirmação dele.

## Modelos de caixinhas (ponto de partida, não verdade)
`python3 -m forecast.tools onboarding --dados dados --modelo 50-30-20` (ou `6-potes`) devolve as linhas prontas para `caixinha` e `decisao`, **sem gravar**. 50/30/20: Warren e Tyagi. Seis potes: T. Harv Eker. Os percentuais são os clássicos de cada método; apresente como sugestão, deixe o usuário ajustar nomes, percentuais e naturezas, e só então grave. Registre na nota que veio do modelo e que o usuário confirmou.

## Regras
- Não decida premissa de negócio por ele. Sugira, diga que é sugestão, grave só o que ele confirmar.
- Dado pessoal e financeiro dele fica só na planilha privada; não vai para o repositório, para logs públicos nem para PR.
- O onboarding só **acrescenta** decisões e premissas. Ele não muda o código, a extração nem o histórico, e sem nenhuma decisão nova o forecast se comporta como antes.
- Se algo falhar (conector fora, contagem de linhas que não bate), pare e diga o que viu.


## Caixinha por transação (fontes sem caixinha, como o Meu Pluggy)
O Pluggy não informa a caixinha. Pergunte por categoria (`mapeamento_categoria`) e, para exceções, por transação: `python3 -m forecast.tools onboarding --caixinha-transacao ID:CAIXINHA` devolve a linha `caixinha_transacao` para a aba `decisao`, sem gravar. O usuário também pode escolher na aba Transações do dashboard e colar as linhas no chat; grave-as na aba `decisao` e confira a contagem. A decisão por transação vale mais que a por categoria.
