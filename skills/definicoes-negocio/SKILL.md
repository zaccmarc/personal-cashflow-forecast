---
name: definicoes-negocio
description: Aprende, registra e aplica as definições de negócio do usuário no forecast financeiro (significado das caixinhas, premissas, quitações, recorrentes aprovadas). Use quando um cálculo depender de uma definição que o usuário ainda não deu, ou quando ele corrigir uma.
---

# Definições de negócio do usuário (camada 5)

O forecast é calculado por código. O que o código **não sabe** é o que as coisas significam para o usuário. Esta skill diz como descobrir isso, registrar e aplicar, sem decidir por ele.

## Onde as definições vivem
Na base de dados do usuário (planilha privada), nas abas `decisao` e `premissa`. Nunca neste repositório, nunca no texto da skill. A skill ensina o processo; o conteúdo é do usuário.

## Quando agir
1. Um cálculo depende de uma definição que não está em `decisao` ou `premissa`.
2. O usuário corrige ou muda algo ("agora a caixinha X é para Y").
3. Uma resposta usou um valor padrão e o usuário o confirma ou nega.

## Como perguntar
- **Uma pergunta curta por vez**, com a sugestão e o motivo. Se for sugestão sua, diga que é sugestão.
- Não decida premissas por ele: janelas de tempo, pontos de corte, o que conta como "posso gastar", o que é fixo ou variável, valores e datas de quitação.
- Se a resposta for ambígua, repita a pergunta com as opções possíveis, sem escolher uma.

## Como registrar
- Cada definição vira uma linha em `decisao` (tipo, alvo, `valor_json`, `ativa`, nota) ou em `premissa` (chave, valor, nota).
- Marque sempre a origem na nota: **"Definido pelo usuário"** ou **"Sugestão, a confirmar"**. Uma sugestão só vira definição depois da confirmação dele.
- **Nunca apague.** Para mudar, marque a linha antiga como `ativa = NAO` (e informe a vigência) e crie a nova. O histórico precisa permitir recalcular o passado.
- Tipos de decisão: `significado_caixinha` (natureza: fixo, variável, poupança, quitação, ignorar; rótulo; vigência), `mapeamento_categoria`, `caixinha_transacao` (alvo = id da transação, `{"caixinha": nome}`; vale mais que o mapeamento por categoria), `recorrente_aprovada`, `recorrente_rejeitada`, `entrada_unica`, `destino`, `quitacao_plano`, `premissa`. Do plano mensal: `plano_gasto`, `plano_meta`, `entrada_extra`, `ignorar_recorrente`, `apelidos` (formatos em `docs/mes-a-mes.md`). Do cartão de benefício: `vr_secao`, `vr_categoria`, `vr_categoria_compra` e `vr_estrategia` (`docs/vr.md`).

## Como aplicar
- Toda resposta mostra **quais definições foram usadas** e **quais eram padrão não confirmado**.
- O filtro por caixinha, categoria, tag e conta sempre vem depois do significado: o significado define como o código trata o dinheiro de cada caixinha.
- Se uma definição estiver vencida (vigência) ou faltando, diga e pergunte antes de calcular o que depende dela.

## O que não fazer
- Não inferir o significado de uma caixinha pelo nome do banco, nem o uso de uma seção do VR pelo nome dela.
- Não guardar dado financeiro real em arquivos do repositório, em exemplos ou em mensagens de commit.
- Não alterar a fonte dos dados (AUVP) nem a base extraída; só `decisao` e `premissa` são editáveis por esta skill.
