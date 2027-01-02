---
name: gerar-artefatos-forecast
description: Gera e publica os dois artefatos do forecast (dashboard completo e calculadora de compra para celular) com as tools dashboard e calculadora. Use ao atualizar o painel, na rotina agendada ou quando pedirem "atualize o dashboard/a calculadora".
---

# Gerar e publicar o dashboard e a calculadora

Os dois saem do mesmo motor e dos mesmos dados; só o formato muda. Rode **sempre os dois juntos**, para os números não divergirem.

| Artefato | Para quê | Comando |
|---|---|---|
| **Dashboard** ("Forecasting") | Ver o calendário dia a dia, o comportamento, os tipos de gasto e a visão mês a mês com a lista de compras | `python3 -m forecast.tools dashboard --dados dados --saida dashboard.html` |
| **Calculadora** ("Calculadora de compra") | Celular: valor, data e forma de pagar; diz se cabe, o teto por dia, semana e mês e os saldos | `python3 -m forecast.tools calculadora --dados dados --saida calculadora.html` |

Os dois aceitam `--hoje AAAA-MM-DD`. Cada comando devolve `{"arquivo", "bytes"}`.

## Passo a passo
1. **Dados em dia.** Os arquivos em `dados/` precisam ser da rodada de hoje (rotina "atualizar" da skill `forecast-financeiro`). Se estiverem velhos, atualize antes.
2. **Testes.** `python3 -m pytest -q tests` deve passar. O teste `test_calculadora` compara a calculadora com a tool `cenario`; se falhar, **não publique**, porque os dois cálculos divergiram.
3. **Gerar** os dois arquivos com os comandos acima.
4. **Conferir** o HTML: a data embutida é a de hoje, não há erro no console (abrir com Playwright em 390 px de largura para a calculadora) e todo gráfico tem rótulos de valor.
5. **Publicar como artifact privado**, atualizando o que já existe (mesmo link): procure pelo título ("Forecasting" e "Calculadora de compra"), leia a versão atual e publique por cima com `base_version`. Só crie um novo se não existir. Nunca altere quem pode ver; o artifact fica privado.
6. **Reportar**: os dois links, a data dos dados e o que mudou desde a última rodada.

## Aba Compras (só leitura)
- Mostra sempre 7 meses, do atual em diante, com o histórico recolhido (entrou, gastos, metas, com quanto termina, menor saldo) e, abaixo, a lista da aba `compra` e o "Resumo e recomendação", que o código monta para cada escolha dos botões. Regras em `docs/mes-a-mes.md`. Ninguém digita na página: tudo muda pela conversa (skill `forecast-financeiro`, "Mês a mês" e "Lista de compras") e aparece ao republicar.
- Quando o limite de outras coisas já vale, "Janeiro até agora" (o nome do mês atual) mostra o usado, o que resta e o que foi contado.
- Os botões (outras coisas por mês e quanto guardar) só comparam; a escolha gravada na planilha é a primeira. Confira antes de publicar: os números da página são os do comando `meses`.
- A aba Forecasting segue o plano gravado (padrão dos botões). Confira antes de publicar: o menor saldo e o saldo no fim de cada mês são iguais nas duas abas. Item comprado conta no saldo até o extrato trazer a transação; depois, quem conta é ela.

## Aba VR (só leitura, extração manual)
- Mostra quanto resta da recarga no total e por caixinha (seção do cartão), as saídas do mês, cada semana (WK) com quanto pode gastar e quanto já gastou, as regras dele, os movimentos e, no final, os avisos (extração manual e o que falta dizer). Vem de `vr_transacao`, das decisões `vr_*` e da premissa `vr_mes_recarga`; guia em `docs/vr.md`.
- Some quando a premissa `vr_usa` é `nao`. Sem configuração, só explica como começar.
- Confira antes de publicar: os números são os do comando `vr` e nenhum outro número do painel mudou por causa do VR.

## Regras
- O HTML contém **dados reais** (saldos e transações no dashboard; série de saldo na calculadora). Não vai para o git, para `/mnt/project-files/projetos/` nem para nenhum lugar público. Fica no diretório de trabalho e no artifact privado.
- Ids e links dos artifacts não entram no repositório.
- Regra da calculadora: "cabe" = saldo nunca abaixo da reserva só com os compromissos; "cabe, mas aperta" = cabe, mas o ritmo habitual (média de 90 ou de 180 dias) estoura. É regra sugerida, não decidida pelo usuário.
- Se uma tool falhar, pare e reporte; não publique arquivo parcial.
