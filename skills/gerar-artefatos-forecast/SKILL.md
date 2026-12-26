---
name: gerar-artefatos-forecast
description: Gera e publica os dois artefatos do forecast (dashboard completo e calculadora de compra para celular) com as tools dashboard e calculadora. Use ao atualizar o painel, na rotina agendada ou quando pedirem "atualize o dashboard/a calculadora".
---

# Gerar e publicar o dashboard e a calculadora

Os dois saem do mesmo motor e dos mesmos dados; só o formato muda. Rode **sempre os dois juntos**, para os números não divergirem.

| Artefato | Para quê | Comando |
|---|---|---|
| **Dashboard** ("Forecast de caixa") | Ver o mês, o calendário dia a dia, o comportamento e os tipos de gasto | `python3 -m forecast.tools dashboard --dados dados --saida dashboard.html` |
| **Calculadora** ("Calculadora de compra") | Celular: valor, data e forma de pagar; diz se cabe, o teto por dia, semana e mês e os saldos | `python3 -m forecast.tools calculadora --dados dados --saida calculadora.html` |

Os dois aceitam `--hoje AAAA-MM-DD`. Cada comando devolve `{"arquivo", "bytes"}`.

## Passo a passo
1. **Dados em dia.** Os arquivos em `dados/` precisam ser da rodada de hoje (rotina "atualizar" da skill `forecast-financeiro`). Se estiverem velhos, atualize antes.
2. **Testes.** `python3 -m pytest -q tests` deve passar. O teste `test_calculadora` compara a calculadora com a tool `cenario`; se falhar, **não publique**, porque os dois cálculos divergiram.
3. **Gerar** os dois arquivos com os comandos acima.
4. **Conferir** o HTML: a data embutida é a de hoje, não há erro no console (abrir com Playwright em 390 px de largura para a calculadora) e todo gráfico tem rótulos de valor.
5. **Publicar como artifact privado**, atualizando o que já existe (mesmo link): procure pelo título ("Forecast de caixa" e "Calculadora de compra"), leia a versão atual e publique por cima com `base_version`. Só crie um novo se não existir. Nunca altere quem pode ver; o artifact fica privado.
6. **Reportar**: os dois links, a data dos dados e o que mudou desde a última rodada.

## Aba Compras (só leitura)
- Mostra a aba `compra` da planilha, o orçamento por caixinha e mês e o saldo com e sem as compras. Ninguém digita na página: a lista muda pela conversa (skill `forecast-financeiro`, "Lista de compras") e aparece ao republicar.
- A lista não entra no cálculo das outras abas nem em `decisao`. Item comprado conta no saldo até o extrato trazer a transação; depois, quem conta é ela.

## Regras
- O HTML contém **dados reais** (saldos e transações no dashboard; série de saldo na calculadora). Não vai para o git, para `/mnt/project-files/projetos/` nem para nenhum lugar público. Fica no diretório de trabalho e no artifact privado.
- Ids e links dos artifacts não entram no repositório.
- Calculadora e dashboard usam as mesmas regras: "cabe" = saldo nunca abaixo da reserva só com os compromissos; "cabe, mas aperta" = cabe, mas o ritmo habitual (90 dias ou 12 semanas) estoura. É regra sugerida, não decidida pelo usuário.
- Se uma tool falhar, pare e reporte; não publique arquivo parcial.
