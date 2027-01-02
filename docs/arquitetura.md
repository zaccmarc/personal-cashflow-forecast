# Forecast financeiro: escopo e arquitetura da solução

*Este arquivo define **como o sistema é construído em código**; o Claude só chama as ferramentas.*

## Objetivo
Um sistema em código que extrai os dados do AUVP, guarda o bruto numa planilha privada do Google Drive, normaliza, calcula o forecast de forma determinística e o expõe por ferramentas (para o Claude e outros agentes) e por um dashboard. O Claude conduz a conversa e explica; **não calcula**.

## Princípios
1. **Bruto primeiro.** Tudo que a fonte devolve é guardado como veio, só acrescentando, nunca alterando.
2. **Suas decisões ficam separadas do dado.** Aprovar recorrente, marcar 13º, corrigir dia de fechamento: tudo numa tabela de decisões, aplicada por cima na leitura.
3. **Fonte trocável.** Só a extração e a normalização conhecem o AUVP. O resto trabalha num esquema único (vale para Open Finance no futuro).
4. **Só leitura na fonte.** Lista branca das 8 ferramentas de leitura; nenhuma escrita no AUVP, mesmo com chave que escreve.
5. **Dado real nunca em repositório público.** O repositório será público, como projeto de portfólio. Os dados vivem numa **planilha privada do Google Drive**, e o código só recebe o id da planilha por variável de ambiente. Testes e exemplos só com dados fictícios.
6. **Planilha é a fonte; SQLite é cópia de trabalho.** A cada execução, as abas são carregadas num SQLite em memória, o motor calcula nele e só o que mudou volta para a planilha. O SQLite é descartável e nunca é versionado.
7. **Simulação não grava.** "E se eu comprar X?" é uma chamada com parâmetro; não altera dado nem decisões.

## Camadas
```
1 Extração ─▶ 2a Bruto ─▶ 2b Normalização ─▶ 2c Derivados ─▶ 4 Tools e Dashboard
                │              │                  ▲  (recorrentes, fatura,       ▲
                ▼              ▼                  │   parcelas, forecast)        │
              3 Armazenamento: planilha (fonte) + SQLite em memória (cópia de trabalho) ◀── decisões do usuário (seta 5) ───────────┘
```
| Camada | O que faz | Onde fica no código |
|---|---|---|
| 1 Extração | Chama o AUVP (leitura), 1 req/s, grava o payload | `forecast/auvp.py`, `forecast/extrair.py` |
| 2a Bruto | Payload cru com data da extração e hash | tabela `raw_extracao` |
| 2b Normalização | Transforma em contas, transações, faturas e saldos num esquema único | `forecast/normalizar.py` |
| 2c Derivados | Recorrentes, parcelas, fatura aberta, saldo projetado (motor atual) | `forecast/recorrentes.py`, `cartao.py`, `caixa.py` |
| 3 Armazenamento | Interface `Armazenamento` com dois destinos: `PlanilhaSheets` (real) e `SqliteMemoria` (testes). Carrega as abas no SQLite, grava de volta só o que mudou | `forecast/armazenamento.py`, `forecast/banco.py` |
| 4 Tools e Dashboard | Funções finas que chamam o motor; dashboard lê o banco | `forecast/tools.py`, `dashboard/` |
| 5 Decisões | Tabela de decisões do usuário, lida pelas camadas 2c e 4 | `forecast/decisoes.py` |

## Esquema (uma aba da planilha por tabela; o mesmo esquema no SQLite)
Cada aba é uma tabela, com a primeira linha como cabeçalho. A chave única é imposta no SQLite antes de gravar na planilha.
- `raw_extracao(id, fonte, ferramenta, parametros_json, extraido_em, hash)`: só inserção. Guarda a extração e o hash, não o JSON completo (limite de tamanho de célula do Sheets); o dado bruto está nas linhas de `transacao` como vieram.
- `conta(id, fonte, id_externo, nome, tipo, subtipo)`.
- `saldo_snapshot(conta_id, extraido_em, saldo)`: um por extração; constrói o histórico de saldos que o AUVP não guarda.
- `transacao(fonte, id_externo, conta_id, data, descricao, valor, tipo, interna, ignorada, mes_referencia, categoria_id, tags_json, visto_primeira_vez, visto_ultima_vez, raw_id)`: chave única `(fonte, id_externo)`; reextração atualiza `visto_ultima_vez`.
- `fatura(fonte, id_externo, conta_id, vencimento, total, status, pago_em, fechamento)`.
- `caixinha(fonte, id_externo, nome, tipo_fonte, meta_pct)`: vem do orçamento do AUVP (Custos Fixos, Conforto, Prazeres, Conhecimento, Metas, Liberdade Financeira). `tipo_fonte` = SPENDING ou SAVINGS, como o AUVP classifica.
- `categoria(fonte, id_externo, nome)` e `transacao.caixinha_id`: a caixinha de cada transação, vinda das transações do orçamento.
- `decisao(id, criada_em, tipo, alvo, valor_json, ativa)`: tipos: `recorrente_aprovada`, `recorrente_rejeitada`, `entrada_unica`, `premissa`, `significado_caixinha`, `destino`; os do plano mensal (`plano_gasto`, `plano_meta`, `entrada_extra`, `ignorar_recorrente`, `apelidos`) estão em `mes-a-mes.md`.
- `premissa(chave, valor, atualizada_em)`: dia de fechamento do cartão, dia de pagamento, fim do mês, janela de recorrentes.

## Filtro e significado das caixinhas 
**Todas as ferramentas aceitam um filtro**, aplicado à base normalizada *antes* de qualquer cálculo: `caixinhas`, `categorias`, `tags`, `contas` e período. Ex.: "saldo projetado só com Conforto e Prazeres", "recorrentes só de Custos Fixos". Sem filtro, vale tudo. O filtro é uma função única (`forecast/filtro.py`), usada por motor, tools e dashboard, para o número ser o mesmo em todos.

**O que cada caixinha significa é decisão do usuário (camada 5)**, não da fonte. Exemplo: uma caixinha de metas pode ser poupança ou a quitação de uma dívida, e isso pode mudar com o tempo. Cada caixinha tem em `decisao` do tipo `significado_caixinha`:
- `natureza`: `fixo`, `variavel`, `poupanca`, `quitacao` ou `ignorar`. Define como o cálculo trata o dinheiro (comprometido, estimado, guardado, destinado a quitar algo, fora da conta). `quitacao` é dinheiro com destino e prazo (ex.: quitar uma dívida): entra como comprometido, não como poupança.
- `rotulo`: texto livre ("quitação X"), que aparece nas respostas.
- `vigencia`: de/até, para o significado poder mudar sem reescrever o histórico.
Padrão enquanto o usuário não definir: o que o AUVP diz (SPENDING = variável, SAVINGS = poupança), sempre mostrado como "padrão, não confirmado".

## Skill de definições de negócio (camada 5, sobe junto com o escopo)
O repositório inclui uma skill (`skills/definicoes-negocio/SKILL.md`) que ensina o agente a **aprender, registrar e aplicar** as definições de negócio do usuário: significado das caixinhas, premissas, plano de quitação, recorrentes aprovadas. A skill é o **processo** (quando perguntar, uma pergunta curta com sugestão, registrar origem, nunca apagar, mostrar as definições usadas em cada resposta). O **conteúdo** das definições fica só na base privada do usuário (abas `decisao` e `premissa`); o repositório público não tem nenhuma definição pessoal.

## Base de dados (planilha privada)
Uma planilha privada do usuário, com uma aba por tabela (`premissa`, `decisao`, `caixinha`, `categoria`, `conta`, `saldo_snapshot`, `transacao`, `fatura`, `raw_extracao`, `previsao`). O repositório nunca contém dados: o código recebe o id da planilha por variável de ambiente.

## Versão 1 : forecast rolante, diário e semanal, 2 meses

**Pergunta que a versão responde:** dados os gastos, o saldo e o futuro comprometido, quanto eu posso gastar **por dia, por semana e por mês**, olhando sempre os próximos 2 meses.

**Simples de propósito.** Finança pessoal não é complexa nem estável, então sem modelo pesado. Duas formas de estimar o gasto variável, as duas disponíveis e comparáveis:
- **Média curta (`regra_de_tres`):** média diária do gasto variável nos últimos 90 dias, vezes os dias do período.
- **Média longa (`media_longa`):** a mesma conta nos últimos 180 dias. Substituiu a regressão linear, que no teste retroativo errou mais do que repetir o mês anterior; a regressão continua só em `testar-previsao`.

**Rolante e diário:** a cada extração o horizonte é recalculado: de hoje até hoje + 2 meses, dia a dia, e agrupado por semana e por mês. Cada previsão feita é guardada (aba `previsao`) para depois comparar com o realizado.

**Componentes do saldo projetado dia a dia** (o que já existe no motor, estendido a 2 meses):
1. Saldo de hoje das contas correntes.
2. Entradas esperadas (recorrentes aprovadas).
3. Comprometido: recorrentes de saída, parcelas já lançadas, faturas do cartão (a aberta e as seguintes). Assinatura ou cobrança fixa que vem no cartão entra na fatura do ciclo em que cai, nunca como saída direta do saldo.
4. Gasto variável estimado (média de 90 ou de 180 dias), só o que não é recorrente nem parcela.

**Definição de "posso gastar" (sugestão, a confirmar):** o maior gasto diário constante *d* tal que o saldo projetado, depois de descontar *d* por dia, **nunca fique abaixo da reserva** em nenhum dia dos próximos 2 meses.
`d = mínimo, sobre os dias t do horizonte, de (saldo comprometido em t − reserva) / t`
Semana = 7·d; mês = 30·d. O dia que define *d* é o "dia crítico", e a resposta o mostra. Usa o ponto mais apertado, e não só o saldo final, porque é ali que o dinheiro acaba.

**Fora desta versão:** faixas de incerteza (P10 a P90), modelos de série temporal, orçamento por meta, "e se" com várias compras. O "e se eu comprar X" simples continua, porque é uma chamada com um valor a mais.

**Premissas do usuário:** reserva mínima em reais; janela do gasto variável (sugestão: 90 dias para a média curta, 180 para a longa); compra no cartão conta no dia da compra para o "posso gastar" (conservador), embora saia do caixa na fatura.

## Estrutura do repositório (público, sem dados)
```
forecast/            código do motor, extração, banco, filtro, tools
tests/               testes com dados fictícios
dashboard/           gerador do dashboard a partir do banco
docs/                escopo, arquitetura
skills/              definicoes-negocio (processo, sem dados pessoais)
.env.example         FORECAST_PLANILHA_ID, AUVP_API_KEY (sem valores)
```
Nenhum dado real fica no repositório: `FORECAST_PLANILHA_ID` aponta para a planilha privada no Drive. Para testes, `SqliteMemoria` com `sintetico.py`.

## Fases e marcos
| Fase | Entrega | Marco verificável |
|---|---|---|
| A. Armazenamento | `armazenamento.py`, `banco.py`, `extrair.py`, `normalizar.py`, planilha criada com as abas | extrair duas vezes não duplica; contagem da planilha = contagem do AUVP; testes fictícios passam |
| B. Motor sobre o banco | motor atual lendo do SQLite, premissas e decisões aplicadas | saldo de dezembro igual ao do dashboard de 05/12 |
| C. Tools | `tools.py` em JSON (CLI) para o Claude chamar | as 4 perguntas respondidas por chamada de ferramenta |
| D. Dashboard | gerado a partir do banco, atualizável | refaz as 4 visões de hoje sem edição manual |
| E. Variável e rolante | gasto variável (médias de 90 e 180 dias), horizonte de 2 meses diário/semanal/mensal, `previsao` guardada, comparação com o realizado | "posso gastar" por dia, semana e mês; erro médio e viés medidos sobre previsões guardadas |

## Estado da v1
| Fase | Estado | Onde |
|---|---|---|
| A. Armazenamento e extração | pronta: extração incremental sem duplicar, bruto com hash, normalização, planilha como fonte (gravada e lida pelo Claude via conector) | `extrair.py`, `extracao_cli.py`, `pipeline.py`, `armazenamento.py` |
| B. Motor e camada 5 | pronta: premissas e decisões aplicadas na leitura | `servico.py`, `decisoes.py` |
| C. Tools | prontas: `posso-gastar`, `saldo`, `proximos`, `cenario`, `registrar-previsao`, `avaliar`, `testar-previsao`, `extrair`, todas com filtro | `tools.py` |
| D. Dashboard | pronto, gerado por código | `dashboard.py`, `dashboard/template.html` |
| E. Variável e rolante | pronta: médias de 90 e 180 dias lado a lado, teste retroativo (WAPE), previsão guardada, erro médio e viés | `variavel.py`, `previsao.py`, `backtest.py` |
| Agente | skill com a rotina de atualizar, responder e registrar definições | `skills/forecast-financeiro/` |

Fora da v1: `PlanilhaSheets` pela API do Google (para rodar sem o Claude), faixas de incerteza, "e se" com várias compras de uma vez.

**Visão mês a mês** (`forecast/meses.py`): meses reais e planejados a partir das transações, da aba `compra` e das regras em `decisao`. O cálculo é todo em Python, inclusive as combinações dos botões; o dashboard e o comando `meses` só mostram. `forecast/acompanhamento.py` separa, no mês em andamento, o que foi planejado do que foi para outras coisas, e o plano desconta isso do limite. Ver `mes-a-mes.md`.

**VR** (`forecast/vr.py`): cartão de benefício, com extração manual (extrato em PDF baixado pelo usuário). Fica na aba `vr_transacao` e só é lido pela aba VR do dashboard e pelo comando `vr`; o motor de caixa não o enxerga. As regras de cada seção são decisões do usuário (`vr_secao`, `vr_estrategia`, premissa `vr_mes_recarga`). Ver `vr.md`.

## Riscos
- Planilha não protege contra duplicata nem edição manual errada. Mitigação: chave única no SQLite antes de gravar; abas de dado extraído só recebem linhas novas; só as abas de decisões e premissas são para edição manual.
- Limites do Sheets (tamanho de célula, cotas da API). Para ~1.300 transações não pesam; revisar se o volume crescer muito.
- A chave atual **escreve** no AUVP. Mitigação: lista branca no código; pedir à AUVP uma chave só de leitura.
- O AUVP marca pagamentos de fatura de forma inconsistente. Mitigação: visão de caixa, que não depende dessa marcação.
- Só ~17 meses de histórico. Mitigação: guardar tudo desde a primeira extração.

## Fonte alternativa: Meu Pluggy (opcional)
`forecast/fontes/pluggy.py` lê o Meu Pluggy só para leitura (lista branca; `/v2/transactions`, pois a v1 devolve 410) e converte para a mesma linha da aba `transacao` (`fonte = pluggy`). O sinal vem do campo `type`; a parcela (N de M), quando informada, entra na descrição como `N/M`, que o motor de parcelas já entende. O AUVP continua a fonte padrão: nada no motor muda. Para comparar as duas, rode `python3 -m forecast.tools comparar-fontes --dados PASTA --item <itemId>`; o comando só lê e não grava. Diferenças esperadas: o Pluggy tem cerca de 12 meses de histórico (o AUVP, mais), traz lançamentos futuros do cartão e pode listar pares de entrada e saída que o AUVP não mostra.

Dashboard com as duas fontes: `python3 -m forecast.dashboard --dados PASTA --saida arq.html --pluggy-item <itemId>` embute os dois resultados e mostra o botão AUVP | Pluggy no topo (sem `--pluggy-item`, o dashboard é o de sempre). No modo Pluggy, contas, saldos e transações vêm do Pluggy; caixinha, transferência interna e as decisões `ignorar_transacao` vêm do AUVP quando a transação casa por data e valor (o Pluggy não informa caixinha). Quem não casa fica "Sem caixinha". A calculadora do celular tem o mesmo botão (`--calculadora --pluggy-item`).

Caixinha no modo Pluggy: o Pluggy não informa caixinha, então quem usa essa fonte diz em qual entra cada transação, de três jeitos, do mais forte ao mais fraco: (1) decisão `caixinha_transacao` (alvo = id da transação, valor `{"caixinha": nome}`), criada na aba **Transações** do dashboard (o dashboard só gera as linhas; o Claude grava na aba `decisao`) ou por `onboarding --caixinha-transacao ID:CAIXINHA`; (2) decisão `mapeamento_categoria` para uma categoria inteira; (3) sem caixinha (entra no variável). `--parear-auvp` existe só para quem tem as duas fontes e quer comparar: herda a caixinha do AUVP.
