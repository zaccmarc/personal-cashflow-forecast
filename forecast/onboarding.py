"""Onboarding do agente: o que falta configurar e modelos de caixinhas (padrões da literatura).

Só lê. Nada aqui grava na planilha nem muda o cálculo; tudo é sugestão, até o usuário confirmar.
"""
from __future__ import annotations
from datetime import date
import calendar, json, os
from .vr import resumo as resumo_vr, usa_vr
from .decisoes import PADRAO, ler_premissas, ler_decisoes, naturezas

# Percentuais clássicos de cada método; são ponto de partida, a decisão é do usuário.
MODELOS = {
    "50-30-20": {
        "fonte": "Warren e Tyagi, All Your Worth (2005)",
        "caixinhas": [("Necessidades", 50, "fixo"), ("Desejos", 30, "variavel"), ("Poupança e dívidas", 20, "poupanca")],
    },
    "6-potes": {
        "fonte": "T. Harv Eker, Secrets of the Millionaire Mind (2005), os seis potes",
        "caixinhas": [("Necessidades", 55, "fixo"), ("Liberdade financeira", 10, "poupanca"), ("Educação", 10, "variavel"),
                      ("Poupança de longo prazo", 10, "poupanca"), ("Lazer", 10, "variavel"), ("Doação", 5, "variavel")],
    },
}

PERGUNTAS = {
    "reserva_minima_brl": "Qual saldo mínimo você quer manter na conta, mesmo no pior dia? (padrão 0)",
    "cartao_dia_fechamento": "Em que dia do mês a fatura do cartão fecha?",
    "cartao_dia_pagamento": "Em que dia a fatura é paga?",
    "janela_regra_de_tres_dias": "Quantos dias de histórico usar para a média do gasto variável? (padrão 90)",
    "janela_regressao_semanas": "Quantas semanas usar na tendência do gasto variável? (padrão 12)",
}


def linhas_modelo(nome: str) -> dict:
    """Linhas prontas para `caixinha` e `decisao` (significado_caixinha) de um modelo. Não grava nada."""
    m = MODELOS[nome]
    caixinhas, decisoes = [], []
    for i, (n, pct, nat) in enumerate(m["caixinhas"], 1):
        caixinhas.append({"fonte": "manual", "id_externo": f"m{i}", "nome": n, "tipo_fonte": "", "meta_pct": pct})
        decisoes.append({"id": f"onb-{nome}-{i}", "tipo": "significado_caixinha", "alvo": n,
                         "valor_json": '{"natureza":"%s"}' % nat, "ativa": "SIM",
                         "nota": f"sugestão do modelo {nome} ({m['fonte']}); não confirmado"})
    return {"modelo": nome, "fonte": m["fonte"], "caixinha": caixinhas, "decisao": decisoes}


GUIAS_FONTE = {
    "auvp": {
        "nome": "AUVP Finance (agregador com conector MCP)",
        "variaveis": ["AUVP_API_KEY"],
        "etapas": [
            "Ter conta no AUVP Finance com os bancos já conectados lá. Sem conta no AUVP, use o Meu Pluggy ou a opção manual.",
            "Gerar uma chave de API no AUVP, de preferência só de leitura (a chave de escrita funciona, mas o código só chama as 8 ferramentas de leitura da lista branca).",
            "No ambiente de nuvem do projeto, definir AUVP_API_KEY (ou usar Segredos de rede, se o ambiente tiver). Nunca colar a chave no chat nem commitar.",
            "Numa sessão nova, rodar `extrair` (modo preparar do orquestrador) e conferir a contagem de linhas gravadas por aba.",
        ],
        "nao_fazer": ["colar a chave no chat", "usar ferramentas de escrita do AUVP"],
    },
    "manual": {
        "nome": "Sem fonte automática (planilha preenchida à mão ou por extrato)",
        "variaveis": [],
        "etapas": [
            "Criar a planilha com `python3 -m forecast.tools modelo-planilha` (uma aba por tabela).",
            "Em `conta`: uma linha por conta (fonte = manual, id_externo único, nome, tipo BANK para conta corrente e CREDIT para cartão).",
            "Em `saldo_snapshot`: o saldo atual de cada conta corrente e a data. Atualize quando quiser que o forecast parta de um saldo novo.",
            "Em `transacao`: uma linha por lançamento (fonte = manual, id_externo único, data AAAA-MM-DD, descrição, valor com sinal: entrada positiva, saída negativa). O usuário pode colar o extrato do banco (CSV ou texto) no chat e o agente converte para essas linhas, sem gravar antes de mostrar.",
            "Para parcelas e entradas futuras que o extrato não mostra, use as perguntas do onboarding (`--parcelas`, entradas extras). Defina a premissa `fonte_ativa = manual` se a planilha também tiver linhas de outra fonte.",
            "Classificar as transações por caixinha na aba Transações do dashboard e colar as linhas no chat.",
        ],
        "nao_fazer": ["misturar na mesma planilha, sem `fonte_ativa`, linhas de duas fontes que mostram as mesmas compras"],
    },
    "pluggy": {
        "nome": "Meu Pluggy (Open Finance)",
        "variaveis": ["PLUGGY_CLIENT_ID", "PLUGGY_CLIENT_SECRET"],
        "etapas": [
            "Criar a conta pessoal em meu.pluggy.ai e conectar cada banco (Nubank, BTG etc.), autorizando no app do próprio banco. Cada banco precisa ser autorizado à parte; o consentimento vence em 1 ano e se renova na mesma tela.",
            "Criar a conta de desenvolvedor em dashboard.pluggy.ai (login diferente da conta pessoal) e ativar a verificação em dois passos com um app autenticador. Guarde os códigos de recuperação num gerenciador de senhas.",
            "No assistente de boas-vindas, 'Nome do time' é livre (ex.: Pessoal) e o convite de colaboradores fica em branco. O assistente tem 5 passos (sobre você, credenciais, Connect Token, widget, webhooks).",
            "Os passos Connect Token, widget e webhooks do assistente trazem código de exemplo (Next.js, Flask) para quem constrói um app com tela que abre o Pluggy Connect para seus clientes. Não hospedamos nada, então não é preciso colar nem rodar esse código. Se o Dashboard não deixar concluir sem eles, use 'pular'. A confirmar com as telas reais: onde o Dashboard mostra o itemId de cada banco ligado ao Meu Pluggy (na documentação, o itemId é copiado à mão do Dashboard).",
            "Em 'Suas credenciais', copiar o Client ID e gerar o Client Secret. O secret só aparece uma vez: copie na hora. Nunca cole o secret no chat, em issue ou em PR.",
            "No ambiente de nuvem do projeto (Project settings > Ambiente > Editar > Variáveis de ambiente), acrescentar duas linhas: PLUGGY_CLIENT_ID=... e PLUGGY_CLIENT_SECRET=... (sem aspas). Quem usa o ambiente consegue ler esses valores; se o ambiente tiver Segredos de rede e funcionar para o corpo do login, prefira. Salvar.",
            "No Dashboard, abrir a demonstração do widget (Pluggy Connect). Na lista de instituições, aba Pessoal, aparecem só 'Sandbox' (dados falsos, não use) e 'MeuPluggy': escolher **MeuPluggy**, entrar com a conta pessoal de meu.pluggy.ai e autorizar os bancos desejados (a autorização é por banco). Isso cria um item por conexão; anotar o itemId de cada um (a confirmar onde o Dashboard o mostra). O itemId não é segredo forte, mas também não vai para o repositório.",
            "Abrir uma sessão nova: só ela enxerga as variáveis. Rodar `onboarding --fonte pluggy` e conferir que as duas aparecem como definidas.",
            "Teste só de leitura antes de trocar a fonte: cobertura de bancos, tamanho do histórico, compras do cartão do ciclo atual, parcelas futuras e transferências entre contas próprias. O AUVP continua sendo a fonte até o usuário escolher outra.",
            "Para revogar: desautorizar o banco em meu.pluggy.ai e gerar um novo Client Secret (ou apagar a aplicação) no Dashboard; remover as variáveis do ambiente.",
        ],
        "nao_fazer": ["colar Client Secret, QR code ou código de 2FA no chat", "commitar credenciais ou id de item no repositório",
                      "trocar a fonte padrão sem o usuário confirmar depois de comparar as duas"],
    },
}


def guia_fonte(nome: str) -> dict:
    """Passo a passo para conectar uma fonte de dados. Só lê: informa se as variáveis de ambiente existem, nunca o valor."""
    g = GUIAS_FONTE[nome]
    return {**g, "variaveis_definidas": {v: bool(os.environ.get(v)) for v in g["variaveis"]}, "nada_foi_gravado": True}


def linhas_parcelas(descricao: str, valor_parcela: float, primeira_data: str, n: int, ja_pagas: int = 0) -> dict:
    """Parcelas que ainda vão cair de uma compra parcelada, como linhas `evento_futuro` para `decisao`. Não grava.
    `primeira_data` é a data da 1ª parcela; `ja_pagas` pula as que já saíram. Uso: quando a fonte não traz as parcelas futuras."""
    d0 = date.fromisoformat(primeira_data)
    linhas = []
    for i in range(ja_pagas, n):
        z = d0.year * 12 + d0.month - 1 + i
        a, m = z // 12, z % 12 + 1
        dia = min(d0.day, calendar.monthrange(a, m)[1])
        linhas.append({"id": f"onb-parc-{descricao[:12]}-{i + 1}", "tipo": "evento_futuro", "alvo": f"{descricao} {i + 1}/{n}",
                       "valor_json": json.dumps({"data": date(a, m, dia).isoformat(), "valor": -abs(float(valor_parcela)),
                                                 "descricao": f"{descricao} {i + 1}/{n}"}, ensure_ascii=False),
                       "ativa": "SIM", "nota": "parcela declarada pelo usuário; a fonte não traz as parcelas futuras"})
    return {"decisao": linhas}


def linhas_caixinha_transacao(alvo: str, caixinha: str, descricao: str = "") -> dict:
    """Uma linha `caixinha_transacao` para `decisao`: a caixinha que o usuário diz para UMA transação (alvo = id_externo).
    Vale mais que `mapeamento_categoria`. Não grava."""
    return {"decisao": [{"id": f"cx-{alvo}", "tipo": "caixinha_transacao", "alvo": str(alvo),
                         "valor_json": json.dumps({"caixinha": caixinha, "descricao": descricao}, ensure_ascii=False),
                         "ativa": "SIM", "nota": "caixinha dita pelo usuário para esta transação"}]}


def pendencias(dados: dict, hoje: date) -> list[dict]:
    """O que ainda não foi configurado, na ordem em que vale perguntar."""
    out = []
    if not dados.get("saldo_snapshot"):
        out.append({"id": "saldo", "bloqueia": True, "pergunta": "Sem saldo das contas: rode a extração antes de configurar.",
                    "fonte": "Qual é a sua fonte de dados? AUVP (precisa de conta no AUVP), Meu Pluggy (Open Finance gratuito) ou manual "
                             "(sem conta em nenhum dos dois)."} | {"guias": "onboarding --fonte auvp | pluggy | manual"})
    fontes = {str(t.get("fonte", "")).lower() for t in dados.get("transacao", []) if t.get("fonte")}
    if len(fontes - {"manual"}) > 1 and not str(ler_premissas(dados.get("premissa", [])).get("fonte_ativa") or ""):
        out.append({"id": "fonte_ativa", "bloqueia": False, "grava_em": "premissa", "fontes_na_planilha": sorted(fontes),
                    "pergunta": "A planilha tem transações de mais de uma fonte, e as mesmas compras podem contar duas vezes. "
                                "Qual fonte vale para o cálculo? (grava a premissa fonte_ativa)"})
    datas = [str(t["data"])[:10] for t in dados.get("transacao", []) if t.get("data")]
    dias = (hoje - date.fromisoformat(min(datas))).days if datas else 0
    if dias < 150:
        out.append({"id": "historico", "bloqueia": False,
                    "pergunta": f"Histórico de {dias} dias; o ideal é 6 meses ou mais para detectar recorrentes."})
    definidas = {l["chave"] for l in dados.get("premissa", []) if l.get("chave") and str(l.get("valor", "")) != ""}
    for k, perg in PERGUNTAS.items():
        if k not in definidas:
            out.append({"id": f"premissa:{k}", "bloqueia": False, "pergunta": perg, "padrao": PADRAO.get(k),
                        "grava_em": "premissa"})
    cx = dados.get("caixinha", [])
    dec = ler_decisoes(dados.get("decisao", []))
    if not cx:
        out.append({"id": "caixinhas", "bloqueia": False, "grava_em": "caixinha e decisao",
                    "pergunta": "Você não tem caixinhas. Quer partir de um modelo da literatura ou montar as suas?",
                    "modelos": {k: [c[0] for c in v["caixinhas"]] for k, v in MODELOS.items()}})
    else:
        _, origem = naturezas(cx, dec)
        sem = [c["nome"] for c in cx if origem.get(str(c["id_externo"]), "").startswith("padrão")]
        if sem:
            out.append({"id": "naturezas", "bloqueia": False, "grava_em": "decisao",
                        "pergunta": "Cada caixinha abaixo é fixa, variável, poupança, quitação ou fica fora do cálculo?",
                        "caixinhas": sem})
        mapeadas = {str(d["alvo"]).strip().lower() for d in dec if d.get("tipo") == "mapeamento_categoria"}
        nomes = {str(c["id_externo"]): str(c["nome"]) for c in dados.get("categoria", [])}
        sem_cx = {}
        for t in dados.get("transacao", []):
            if not str(t.get("caixinha_id") or "") and not int(t.get("interna") or 0):
                n = nomes.get(str(t.get("categoria_id")), str(t.get("categoria_id")))
                if n.strip().lower() not in mapeadas:
                    sem_cx[n] = sem_cx.get(n, 0) + 1
        if sem_cx:
            out.append({"id": "mapeamento", "bloqueia": False, "grava_em": "decisao (mapeamento_categoria)",
                        "pergunta": "Em que caixinha entra cada categoria abaixo? (transações sem caixinha entram no variável) "
                                    "Fontes que não informam caixinha (Meu Pluggy) dependem disto. Para uma transação só, use a aba Transações do dashboard.",
                        "ajuda": "python3 -m forecast.tools onboarding --caixinha-transacao ID:CAIXINHA devolve a linha de uma transação, sem gravar",
                        "categorias_sem_caixinha": dict(sorted(sem_cx.items(), key=lambda x: -x[1])[:15])})
    out += _declaracoes(dados, dec, hoje)
    return out


def _declaracoes(dados: dict, dec: list[dict], hoje: date) -> list[dict]:
    """O que nenhuma fonte entrega pronto e só o usuário sabe. Perguntar mesmo que as pendências acima estejam resolvidas."""
    out = []
    tipo = {str(c.get("id_externo")): c.get("tipo") for c in dados.get("conta", [])}
    cartao = [t for t in dados.get("transacao", []) if tipo.get(str(t.get("conta_id_externo"))) == "CREDIT" and t.get("data")]
    eventos = [d for d in dec if d.get("tipo") == "evento_futuro"]
    if not any(float((d.get("valor") or {}).get("valor", 0) or 0) > 0 for d in eventos):
        out.append({"id": "entradas_extras", "bloqueia": False, "grava_em": "decisao (evento_futuro, valor positivo)",
                    "pergunta": "Você espera entradas que não são mensais: 13º, férias, PLR, bônus, restituição? Diga valor "
                                "(ou o que você sabe: salário bruto, data de efetivação, parcelas já recebidas) e a data.",
                    "dica": "Se não souber o valor líquido, estime com as tabelas vigentes de INSS e IRRF (pesquise e cite a fonte), "
                            "diga que é estimativa e registre isso na nota."})
    if not any(str(t["data"])[:10] > hoje.isoformat() for t in cartao):
        out.append({"id": "parcelas_futuras", "bloqueia": False, "grava_em": "decisao (evento_futuro, uma linha por parcela)",
                    "pergunta": "Sua fonte não mostra parcelas que ainda vão cair no cartão. Você tem compras parceladas em andamento? "
                                "Para cada uma: descrição, valor da parcela, data da próxima e quantas faltam.",
                    "ajuda": "python3 -m forecast.tools onboarding --parcelas 'DESCRICAO:VALOR:PRIMEIRA_DATA:N[:JA_PAGAS]' devolve as linhas, sem gravar"})
    meses_cartao = len({str(t["data"])[:7] for t in cartao})
    if meses_cartao < 4:
        out.append({"id": "recorrentes_cartao", "bloqueia": False, "grava_em": "decisao (recorrente_manual)",
                    "pergunta": f"Só há {meses_cartao} mês(es) de compras no cartão, pouco para achar o que se repete. "
                                "Quais assinaturas e cobranças mensais fixas estão no cartão (descrição, valor, dia)?",
                    "dica": "Grave com `forma` = cartao e o dia da cobrança: o motor põe na fatura certa."})
    if not any(d.get("tipo") == "recorrente_manual" for d in dec):
        out.append({"id": "contas_irregulares", "bloqueia": False, "grava_em": "decisao (recorrente_manual)",
                    "pergunta": "Quais contas você paga por boleto ou Pix e que mudam de valor, nome ou dia (água, luz, condomínio, "
                                "transporte, doações)? O histórico não as reconhece sozinho. Diga valor aproximado e dia."})
    if not any(d.get("tipo") == "plano_gasto" for d in dec):
        out.append({"id": "gastos_planejados", "bloqueia": False, "grava_em": "decisao (plano_gasto); o limite em premissa (plano_livre_mensal_brl, plano_livre_inicio)",
                    "pergunta": "O que você gasta por escolha toda semana ou todo mês (feira, passeio, mesada, almoço de família)? "
                                "Diga o valor e quando. E até quanto quer deixar por mês para outras coisas, fora do plano? Entra na visão mês a mês.",
                    "ajuda": "docs/mes-a-mes.md traz os formatos; depois confira com `meses`"})
    if not any(d.get("tipo") == "plano_meta" for d in dec):
        out.append({"id": "meta_mensal", "bloqueia": False, "grava_em": "decisao (plano_meta)",
                    "pergunta": "Você quer guardar dinheiro para algo? Diga para quê, a partir de quando e quanto por mês: um valor fixo, "
                                "o que sobrar no mês ou o máximo que não deixe faltar."})
    if not dados.get("compra"):
        out.append({"id": "compras", "bloqueia": False, "grava_em": "compra",
                    "pergunta": "Você já tem compras em mente para os próximos meses? Basta o nome; preço, data e forma de pagamento "
                                "podem vir depois.",
                    "ajuda": "python3 -m forecast.tools compra-nova --compra 'NOME:VALOR:CAIXINHA[:FORMA[:PARCELAS[:DATA]]]' devolve a linha, sem gravar"})
    out += _vr(dados, dec, hoje)
    return out


def _vr(dados: dict, dec: list[dict], hoje: date) -> list[dict]:
    """VR (cartão de benefício): extração manual, e toda regra é do usuário. Nada vem preenchido."""
    usa = usa_vr(dados)
    if usa is False:
        return []
    if usa is None:
        return [{"id": "vr", "bloqueia": False, "grava_em": "premissa (vr_usa = nao, se não tiver) ou decisao (vr_secao, vr_estrategia)",
                 "pergunta": "Você tem cartão de benefício (VR, VA, multibenefícios) e quer acompanhá-lo aqui? A extração é manual: "
                             "você baixa o extrato no app do cartão e envia. O VR fica separado do dinheiro da conta. "
                             "Se sim: quais são as seções do seu cartão, onde cada uma pode ser usada e para que você quer usá-la?",
                 "ajuda": "docs/vr.md traz o passo a passo e os formatos"}]
    r, out = resumo_vr(dados, hoje), []
    if r["pendencias"]:
        out.append({"id": "vr_secoes", "bloqueia": False, "grava_em": "decisao (vr_secao), vr_saldo e vr_transacao",
                    "pergunta": "O que falta do seu VR, seção por seção:", "itens": r["pendencias"], "ajuda": "docs/vr.md"})
    if not r["categorias_ditas"]:
        out.append({"id": "vr_categorias", "bloqueia": False, "grava_em": "decisao (vr_categoria, uma linha por categoria)",
                    "pergunta": "O extrato não diz o que foi comprado. Em que categorias você quer acompanhar o VR e como reconhecer cada uma: "
                                "de quais seções sai, até que parte da recarga, a partir de ou até que valor por compra? Há uma compra grande do mês para separar?",
                    "ajuda": "docs/vr.md, 'Categorias'"})
    if not r["estrategia"]:
        out.append({"id": "vr_estrategia", "bloqueia": False, "grava_em": "decisao (vr_estrategia)",
                    "pergunta": "Qual é a sua estratégia com o VR: o que ele deve cobrir no mês, para não sair da conta?"})
    return out
