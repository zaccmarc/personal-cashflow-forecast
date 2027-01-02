# personal-cashflow-forecast

Forecast rolante de caixa para finanças pessoais, feito para o **Claude rodar como motor**: o código extrai do AUVP ou do Meu Pluggy (só leitura; ou você preenche à mão, sem nenhum dos dois), guarda tudo numa planilha privada do Google, calcula e responde "quanto posso gastar por dia, semana e mês" nos próximos 2 meses.

*EN: a rolling personal cash-flow forecast designed to be run by Claude as the engine. It reads a finance aggregator, stores everything in a private Google Sheet, and answers "how much can I spend per day/week/month over the next 2 months". Synthetic data only in this repo. Not financial advice.*

## Comece aqui (para você e para o seu Claude)
Abra o Claude (Claude Code ou um chat com acesso a este repositório e aos conectores do Google Drive e Sheets) e cole:

> Leia o `README.md` e o `CLAUDE.md` deste repositório e siga o `CLAUDE.md` à risca: carregue as skills na ordem indicada e comece pelo modo **preparar** (`skills/orquestrador-forecast/SKILL.md`). Se faltar conector, credencial ou id de planilha, me diga o que falta e pare. Nunca me peça para colar chaves no chat: eu as coloco no ambiente.

O Claude lê as skills sozinho a partir do `CLAUDE.md`; você não precisa adicioná-las à mão. O passo a passo abaixo é só o que você mesmo precisa ter pronto.

## O que ele responde
- **Posso gastar?** O teto por dia, semana e mês e o dia crítico, sem e com o gasto variável habitual.
- **Gasto variável, duas formas lado a lado:** média diária de 90 dias (reage mais rápido) e de 180 dias (balança menos). O comando `testar-previsao` mede quanto cada uma teria errado.
- **E se?** Simula um pagamento ou compra sem gravar nada.
- **Mês a mês:** com quanto você termina cada mês, do atual aos próximos 6 (o histórico fica recolhido), com suas contas, compras, gastos planejados e quanto dá para guardar.
- **Lista de compras:** você fala o que quer comprar; a compra entra no mês certo do plano, e o extrato dá baixa quando ela acontece.
- **VR (opcional):** quanto você tem para gastar em cada caixinha do cartão (recarga menos saídas), por mês e por semana, separado do dinheiro da conta. A extração é manual.
- **Filtros** por conta, categoria, caixinha e tag, aplicados antes de qualquer cálculo.
- **Qualidade:** cada previsão é guardada e comparada com o realizado (erro médio e viés).
- **Decisões do usuário** (significado das caixinhas, reserva, pagamentos planejados) ficam numa aba própria e entram no cálculo na leitura.

## Como funciona
```
AUVP / Pluggy / manual ─▶ extrair ─▶ bruto (hash) ─▶ normalizar ─▶ planilha (fonte da verdade)
                                                     │ lida pelo conector
                                                     ▼
                         tools (JSON) ◀─ motor ◀─ cópia de trabalho ─▶ dashboard
```
Quem lê e escreve a planilha é o Claude, pelo conector do Google Sheets. O procedimento está em [skills/forecast-financeiro/SKILL.md](skills/forecast-financeiro/SKILL.md); a arquitetura, em [docs/arquitetura.md](docs/arquitetura.md).

## Usar
1. Conecte o Google Drive e o Google Sheets ao Claude. Não precisa criar a planilha: o agente cria a base (uma aba por tabela, cabeçalhos em `forecast/pipeline.py`, `ABAS`) no seu Drive no modo `preparar`. Se você já tem uma, informe o id.
2. Escolha a fonte de dados (uma por planilha): **AUVP** (`AUVP_API_KEY`, de preferência chave só de leitura), **Meu Pluggy**, gratuito, para quem não tem AUVP (`PLUGGY_CLIENT_ID`, `PLUGGY_CLIENT_SECRET` e o itemId do banco; passo a passo em `python3 -m forecast.tools onboarding --fonte pluggy`) ou **manual** (sem conta em nenhum dos dois; `--fonte manual`). Com o Pluggy, a caixinha de cada transação é dita por você na aba Transações do dashboard.
3. Peça o prompt de "Comece aqui" acima (as skills são lidas do repositório; se quiser instalá-las como skills do Claude, o texto está em [docs/prompt-conexao.md](docs/prompt-conexao.md)) e depois: *"atualize os dados e me diga quanto posso gastar"*.

Sem Claude, os comandos funcionam sobre arquivos exportados da planilha:
```
python3 -m forecast.tools posso-gastar --dados dados
python3 -m forecast.tools meses --dados dados
python3 -m forecast.tools cenario --pagar 1500 --dia 2026-12-09 --dados dados
python3 -m forecast.dashboard --dados dados --saida dashboard.html
```

## Planejar os meses
Conte ao Claude o que se repete e o que você quer guardar: *"gasto R$ 40 na feira toda terça"*, *"almoço com a família no primeiro domingo do mês"*, *"quero guardar o que sobrar"*. Ele grava a regra na aba `decisao` e a aba **Compras** do dashboard mostra quanto entra, quanto sai, com quanto o mês termina e o menor saldo. Botões na página comparam mais gasto livre ou outra forma de guardar, sem gravar nada. Regras e formatos: [docs/mes-a-mes.md](docs/mes-a-mes.md).

## Planejar compras
Fale com o Claude como falaria com alguém: *"quero comprar um tênis de R$ 250 em janeiro, no cartão"*. Só o nome já basta; preço e data podem vir depois.
1. Ele grava o item na aba `compra` da sua planilha e mostra o efeito nos meses.
2. A compra com data e preço entra no mês certo da aba **Compras**, na fatura se for no cartão. A página termina com um resumo: se tudo cabe, quanto sobra por mês para outras coisas, quanto vai para as metas e o que fazer (só leitura). A cada atualização, o limite do mês desconta o que você já gastou; se passar, a meta guarda menos e o Claude sugere o ajuste.
3. Ao atualizar, ele procura a compra no extrato. Se achar uma única candidata clara, dá baixa; se tiver dúvida, pergunta.

Sem Claude, `python3 -m forecast.tools compra-nova --dados dados --compra "Tênis:250:Desejos:cartao:1:2027-01-10"` devolve a linha para colar na planilha.

## Acompanhar o VR (opcional, extração manual)
O cartão de benefício não tem conexão automática: você baixa o extrato de cada seção no app e envia ao Claude (hoje o leitor entende o PDF da BIZ). **Nada vem configurado.** Diga ao Claude *"quero configurar meu VR"* e ele pergunta quais são as suas seções, onde cada uma pode ser usada, para que você quer usá-la, a que mês a recarga pertence e qual é a sua estratégia. O resultado aparece na aba **VR** do dashboard e nunca entra no saldo da conta nem no "posso gastar". Não tem VR? Responda que não e a aba some. Passo a passo: [docs/vr.md](docs/vr.md).

## Documentos
- [CLAUDE.md](CLAUDE.md) e [AGENTS.md](AGENTS.md): instruções para agentes.
- [docs/prompt-conexao.md](docs/prompt-conexao.md): prompt para plugar a ferramenta ao Claude.
- [docs/planilha.md](docs/planilha.md): abas e colunas da base de dados.
- [docs/mes-a-mes.md](docs/mes-a-mes.md): a visão mês a mês e as regras do plano.
- [docs/vr.md](docs/vr.md): o VR, a extração manual e as regras que cada pessoa configura.
- [docs/prompt-portar-para-codex.md](docs/prompt-portar-para-codex.md): prompt para portar a operação para o Codex.
- [docs/arquitetura.md](docs/arquitetura.md): desenho do sistema.

## Desenvolver
```
python3 -m pytest -q tests     # dados 100% fictícios
```
Variáveis: veja `.env.example`. Nenhum dado real entra no repositório.

## Limites conhecidos
- O histórico do AUVP vai até onde a conta foi conectada (confira com `testar-previsao`) e o do Pluggy cerca de 12 meses; com menos de 6 meses na planilha, recorrentes e média longa ficam fracas (o agente avisa).
- A fatura do cartão conta o que o banco já lançou e as cobranças fixas que vêm no cartão (assinaturas), que nunca saem direto do saldo; o resto entra como gasto variável no dia da compra.
- O VR depende de extrato baixado à mão, que não traz o lugar da compra nem o saldo.
- Pagamentos planejados sem data não entram no cálculo; use o cenário.
- Ferramenta educacional, não é aconselhamento financeiro.

Licença MIT.
