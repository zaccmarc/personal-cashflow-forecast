# Prompt de conversão para o Codex

Cole o bloco abaixo no Codex, numa sessão aberta na raiz do repositório clonado. Antes, preencha os campos `<...>` da seção "Ambiente de destino". Este arquivo não tem dado real nem nome de sistema interno; mantenha assim.

Base da pesquisa (documentação oficial do Codex, consultada em 06/12/2026): skills em `.agents/skills`, `AGENTS.md` em camadas, MCP em `config.toml`, tarefas agendadas pelos aplicativos. Os detalhes podem mudar; o prompt manda o Codex conferir a documentação atual antes de agir.

````text
Você vai portar o projeto deste repositório (forecast de caixa pessoal, hoje operado pelo Claude Code) para rodar no Codex dentro do meu ambiente. Trabalhe em uma branch nova, em passos pequenos, e pare para me perguntar sempre que faltar uma informação do ambiente de destino.

## 1. Entenda antes de mexer
Leia, nesta ordem: README.md, CLAUDE.md, docs/arquitetura.md, docs/vr.md, skills/orquestrador-forecast/SKILL.md, skills/forecast-financeiro/SKILL.md, skills/gerar-artefatos-forecast/SKILL.md, skills/definicoes-negocio/SKILL.md. Rode `python3 -m pytest -q tests` e confirme que passa antes de qualquer mudança. Resuma para mim em até 15 linhas como o sistema funciona e o que depende do Claude. Só então siga.

## 2. O que é portátil e o que não é
Portátil, não reescreva: o pacote Python `forecast/` (motor, tools, dashboard, calculadora), `tests/` e `dashboard/*.html`. As tools rodam por `python3 -m forecast.tools <comando>`.
Específico do Claude e a converter:
- `CLAUDE.md` e as skills em `skills/*/SKILL.md` (instruções do agente);
- o uso do conector do Google Sheets para ler e gravar a planilha;
- o uso do AUVP por servidor MCP (só leitura) ou do Meu Pluggy por API (`forecast/fontes/pluggy.py`, só leitura);
- a publicação do dashboard e da calculadora como artifact privado do Claude;
- a rotina agendada.

## 3. Conversão, item a item (confira a documentação atual do Codex antes: developers.openai.com/codex)
1. **Instruções do repositório:** crie `AGENTS.md` na raiz a partir de `CLAUDE.md` (mesmas regras: nenhum dado real no repositório, `dados/` e `dashboard*.html` fora do git, só leitura no AUVP, rodar os testes antes de PR). Mantenha o `CLAUDE.md` como está; o `AGENTS.md` pode apontar para as skills em vez de copiá-las. Respeite o limite de tamanho do AGENTS.md (padrão de 32 KiB).
2. **Skills:** o formato é o mesmo padrão aberto (pasta com `SKILL.md`, frontmatter `name` e `description`). Copie `skills/<nome>/` para `.agents/skills/<nome>/`, que é onde o Codex procura skills de repositório. Não mude o conteúdo dos passos; ajuste só o que citar ferramentas do Claude (nomes de conectores, "artifact", "Claude Code"). Deixe a `description` de cada uma começando pelo caso de uso e pelas palavras de gatilho. Opcional: `agents/openai.yaml` com `policy.allow_implicit_invocation: true`. Valide invocando cada skill por `$nome`.
3. **Planilha:** descreva, em `docs/portabilidade.md`, duas opções e implemente a que eu escolher na seção 5: (a) Google Sheets por MCP/conector, se existir no ambiente de destino; (b) modo arquivos locais, onde `dados/<aba>.json` é a fonte e a leitura/gravação é por script. As tools já aceitam uma pasta de JSONs exportados; para (b) escreva um script `scripts/` que mantenha esses arquivos (extração, acréscimo só de linhas novas, conferência de contagem) e cubra com teste usando dados fictícios.
4. **AUVP:** configure em `~/.codex/config.toml` (ou `.codex/config.toml` do projeto, se confiável) um servidor em `[mcp_servers.auvp]` apontando para o endpoint MCP do AUVP. Use **variável de ambiente** para a credencial (`bearer_token_env_var` ou `env_http_headers`); nunca grave a chave em arquivo versionado. Mantenha a lista branca de leitura em `forecast/auvp.py` e `default_tools_approval_mode` restritivo; as ferramentas de escrita do AUVP devem ficar em `disabled_tools`.
5. **Publicação do dashboard e da calculadora:** o Codex não tem artifact privado do Claude. Substitua a etapa de publicar por <DESTINO_DE_PUBLICACAO>. Enquanto não houver destino, gere os HTML com `python3 -m forecast.tools dashboard|calculadora --dados dados --saida <arquivo>.html` e deixe-os fora do git. Os HTML contêm dados reais: o destino precisa exigir login.
6. **Rotina agendada:** crie a rotina diária pelo mecanismo de tarefas agendadas do Codex (aplicativo desktop ou web; a CLI não gerencia agendamento). O prompt da rotina é: "Use a skill orquestrador-forecast no modo rotina". Horário: <HORARIO>. Aviso: <REGRA_DE_AVISO>. Anote no `docs/portabilidade.md` as limitações (por exemplo, rodar local exige o computador ligado e o aplicativo aberto; execuções sem supervisão usam o sandbox padrão).
7. **Documentação:** atualize README.md com uma seção "Usar com Codex" e deixe `docs/portabilidade.md` com a tabela Claude → Codex do que foi feito.

## 4. Regras que não mudam
- Nenhum dado financeiro real, id de planilha, chave ou link privado vai para o repositório, para logs ou para a conversa. Testes só com dados fictícios (`tests/fixtures.py`).
- VR: extração só manual, fora do saldo da conta, e as regras de cada seção são minhas (`docs/vr.md`). Não automatize o acesso ao app do cartão.
- AUVP só leitura. Nunca chame ferramenta de escrita.
- Não decida premissa de negócio por mim (natureza das caixinhas, reserva, datas de pagamento, regra do "cabe", horário e aviso da rotina). Pergunte com uma sugestão e registre como sugestão.
- Não apague nem renomeie `forecast/`, `tests/` ou `dashboard/`; mudanças neles só se um teste exigir, e então explique.
- Se algo não bater (teste, contagem de linhas, conector), pare e me diga o que viu.

## 5. Ambiente de destino (preenchido por mim)
- Onde o Codex roda: <CLI | app desktop | web/cloud>
- Fonte dos dados: <planilha Google via conector | arquivos locais>
- Destino de publicação do dashboard e da calculadora: <DESTINO_DE_PUBLICACAO>
- Horário da rotina: <HORARIO> · Aviso: <REGRA_DE_AVISO>
- Credencial do AUVP (nome da variável de ambiente): <NOME_DA_VARIAVEL>
Se algum campo estiver em branco, pergunte antes de implementar o item que depende dele.

## 6. Critérios de pronto
1. `python3 -m pytest -q tests` passa, inclusive o teste de paridade entre a calculadora e `cenario`.
2. `AGENTS.md` e `.agents/skills/*` existem e cada skill é encontrada por `/skills` ou `$nome`.
3. Uma rodada completa no modo "atualizar" termina com contagem de linhas conferida e relatório final.
4. `python3 -m forecast.tools dashboard` e `calculadora` geram os dois HTML a partir de `dados/`.
5. Nenhum segredo ou dado real em `git diff` nem em `git log` da branch (rode uma busca por chaves e valores antes de abrir o PR).
6. Abra um PR com o resumo do que foi convertido, o que ficou pendente e as limitações encontradas.

Comece pelo passo 1 e me mostre o resumo antes de editar qualquer arquivo.
````
