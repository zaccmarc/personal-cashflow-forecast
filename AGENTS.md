# AGENTS.md

Instruções para agentes de código (Codex e outros). A fonte de verdade é o [CLAUDE.md](CLAUDE.md): leia-o primeiro e siga a ordem de leitura que ele traz (orquestrador, onboarding, prompt de conexão, planilha, skills). Este arquivo só resume o que não pode ser esquecido.

- O motor é o pacote Python `forecast/` (`python3 -m forecast.tools <comando>`); as skills em `skills/*/SKILL.md` descrevem o procedimento. Para rodar fora do Claude, veja `docs/prompt-portar-para-codex.md`.
- Gasto que se repete, compra ou meta que o usuário contar vira linha na planilha e aparece na visão mês a mês (`python3 -m forecast.tools meses`; formatos em `docs/mes-a-mes.md`). Nunca escreva um item do usuário no código.
- VR (cartão de benefício) tem extração só manual e fica fora do caixa: nunca grave movimento de VR em `transacao`, nunca peça a senha do app e nunca suponha para que serve uma seção; cada pessoa define as regras (`docs/vr.md`).
- Nenhum dado real no repositório (transações, saldos, ids de planilha ou de item, chaves). Testes só com dados fictícios (`tests/fixtures.py`).
- Só leitura nas fontes (AUVP e Meu Pluggy têm lista branca no código). Nada grava na planilha sem o usuário ter visto o que será gravado.
- Não decida premissas do usuário (natureza das caixinhas, reserva, datas): pergunte com uma sugestão.
- Antes de abrir PR: `python3 -m pytest -q tests`.
- Se faltar conector, credencial, planilha ou fonte de dados, diga o quê e pare.
