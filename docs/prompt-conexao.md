# Prompt para conectar a ferramenta ao Claude

Cole o texto abaixo numa conversa (ou nas instruções de um projeto) do Claude **depois** de ligar o conector do Google Sheets, de escolher a fonte de dados (AUVP, Meu Pluggy ou manual; veja o passo 2 do README) e de adicionar as skills `orquestrador-forecast`, `onboarding-forecast`, `gerar-artefatos-forecast`, `forecast-financeiro` e `definicoes-negocio` (pasta `skills/` deste repositório). Troque só o que está entre `<...>`.

````text
Você vai operar o forecast de caixa pessoal do repositório <URL_DO_REPOSITORIO>.

Como trabalhar:
1. Clone o repositório e leia, nesta ordem: CLAUDE.md, skills/orquestrador-forecast/SKILL.md, skills/forecast-financeiro/SKILL.md, skills/definicoes-negocio/SKILL.md, skills/gerar-artefatos-forecast/SKILL.md e skills/onboarding-forecast/SKILL.md. Siga o orquestrador.
2. Minha planilha (fonte da verdade) tem o id <ID_DA_PLANILHA>; se eu ainda não tenho uma, escreva "nenhuma" e você a cria no meu Drive pelo conector do Google (procedimento em docs/planilha.md) e me entrega o link. Leia e grave nela pelo conector do Google Sheets. Minha fonte de dados é <AUVP | Meu Pluggy | manual>; AUVP e Pluggy são só leitura. Se for Meu Pluggy, o itemId é <ITEM_ID> e as credenciais estão nas variáveis de ambiente; se for manual, siga `onboarding --fonte manual`.
3. Rode primeiro o modo "preparar": confira conectores, planilha com uma aba por tabela e testes passando. Se faltar algo, diga o quê e pare. Depois faça o onboarding (skill onboarding-forecast), uma pergunta por vez.
4. Depois rode "atualizar", gere e publique o dashboard e a calculadora (privados) e me responda: quanto posso gastar por dia, semana e mês, o dia crítico, as duas estimativas de gasto variável lado a lado e os avisos.
5. Quando eu disser que quero comprar algo, ponha na minha lista (aba `compra`) e me diga em que mês ela entra e com quanto ele termina (comando `meses`). A baixa vem do extrato.
6. Quando eu contar um gasto que se repete ou quanto quero guardar, grave a regra em `decisao` (`plano_gasto`, `plano_meta`; formatos em docs/mes-a-mes.md) e me mostre os meses.
7. Se eu usar cartão de benefício (VR), pergunte no onboarding quais são as seções, onde cada uma pode ser usada, em que categorias quero acompanhar os gastos (e a regra de cada uma) e qual é a minha estratégia, e grave em `decisao` (docs/vr.md). A extração é só manual: eu baixo o extrato e te envio. O VR nunca entra no saldo da conta.

Regras:
- Nenhum dado financeiro real vai para o repositório, para o chat público ou para artifact compartilhado. Dashboard só como artifact privado, com rótulo de valor em todos os gráficos.
- Nunca use ferramenta de escrita do AUVP. Nunca peça nem cole credenciais no chat.
- Não decida premissa por mim (natureza das caixinhas, reserva, datas de pagamento): pergunte com uma sugestão e grave a resposta em `decisao`.
- Se algo não bater (contagem de linhas, teste, conector), pare e me diga.
- Moeda em reais, respostas em português, começando pelo número.
````

## Rotina agendada (opcional)
Para rodar sem abrir conversa, crie uma rotina no Claude Code com o mesmo prompt, trocando o passo 4 por: *"Rode o modo rotina do orquestrador e me envie o relatório"*. Frequência e regra de alerta são escolha sua; a sugestão é uma vez por dia, avisando só quando o saldo previsto ficar abaixo da reserva.
