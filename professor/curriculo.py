"""As cinco aulas, escritas para quem nunca olhou um grafico.

Roteirizado, nao IA: custo R$ 0 e funciona sem internet. A decisao esta em
aprender/README.md.

O que faz estas aulas valerem mais que um manual qualquer e que elas nao sao
genericas - cada uma usa numero medido NESTE projeto. A EMA foi desligada
porque acertou 50,7% e depois 45,0%; o MACD e lido ao contrario porque errou de
forma consistente; as regras novas acertam mais e perdem mais dinheiro. Isso
nao esta em livro nenhum: esta no dados/backtest_v3.csv desta pasta.

Cada aula termina com um alerta real do dia, quando existe um.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape

from rastreador.alertas import formato
from rastreador.historico import banco as banco_rastreador

CHAVE_NIVEL = "professor.nivel"

# Idade maxima do alerta usado para ancorar a aula. Mesma ideia do quiz: exemplo
# de anteontem nao e "o seu caso de hoje".
ANCORA_IDADE_MAXIMA_HORAS = 24


@dataclass(frozen=True)
class Aula:
    numero: int
    titulo: str
    corpo: str
    usa_ancora: bool = True


AULAS: tuple[Aula, ...] = (
    Aula(
        numero=1,
        titulo="Preço, variação e volatilidade",
        corpo=(
            "Tudo que este programa faz começa em uma pergunta boba: "
            "<b>o preço subiu ou caiu, e quanto?</b>\n\n"

            "A variação é sempre em porcentagem, nunca em reais — porque R$ 1 "
            "num ativo de R$ 2 é enorme e num de R$ 200 é nada.\n\n"

            "<b>O que quase todo mundo erra:</b> porcentagem sem prazo não "
            "quer dizer nada. \"Subiu 2%\" é muito ou pouco?\n\n"

            "Medido nos dois anos de histórico deste programa, o preço de uma "
            "cripto se move, <i>tipicamente</i>:\n"
            "• <b>0,4%</b> em 1 hora\n"
            "• <b>2%</b> em 24 horas\n"
            "• <b>6%</b> em 7 dias\n\n"

            "Então 2% em uma hora é movimento grande — cinco vezes o normal. "
            "Os mesmos 2% em uma semana é o mercado dormindo.\n\n"

            "É daí que sai a <b>faixa neutra</b> do placar: variação menor que "
            "esses números não conta como acerto nem como erro. Sem isso, uma "
            "oscilação de 0,1% viraria \"acertei\" e o placar mentiria para "
            "você.\n\n"

            "<b>Volatilidade</b> é o nome disso: o tamanho habitual do "
            "movimento. Moeda muito volátil sobe rápido e cai rápido — as duas "
            "coisas juntas, sempre. Não existe a que só sobe rápido."
        ),
    ),
    Aula(
        numero=2,
        titulo="Tendência e médias móveis",
        corpo=(
            "Preço puro é serrilhado: sobe, desce, sobe de novo, o dia inteiro. "
            "<b>Média móvel</b> serve para enxergar a direção por baixo do "
            "serrilhado.\n\n"

            "A ideia é simples: em vez do preço de agora, use a média dos "
            "últimos 21 períodos. O resultado é uma linha lisa. Se ela aponta "
            "para cima, chamam de <b>tendência de alta</b>.\n\n"

            "A <b>EMA</b> é uma média que dá mais peso aos dias recentes, para "
            "reagir mais rápido que a média comum.\n\n"

            "O uso clássico é o <b>cruzamento</b>: quando a média curta (21) "
            "passa acima da longa (50), seria sinal de compra.\n\n"

            "<b>E aqui vem a parte que nenhum curso conta.</b> Este programa "
            "testou exatamente isso em dois anos de dados, divididos ao meio:\n"
            "• no primeiro ano, a EMA acertou <b>50,7%</b>\n"
            "• no segundo, <b>45,0%</b>\n\n"

            "Ou seja: no primeiro pedaço parecia funcionar de leve, no segundo "
            "errava mais que acertava. Isso não é uma regra que funciona e "
            "parou — é uma regra que <b>nunca funcionou</b>, e o primeiro "
            "resultado era sorte.\n\n"

            "<b>Por isso a EMA está desligada</b> no config deste programa. "
            "Guardar essa lição vale mais que decorar a fórmula: se um padrão "
            "não se repete na metade que você não usou para descobri-lo, ele "
            "não existe."
        ),
    ),
    Aula(
        numero=3,
        titulo="RSI e MACD: o que dizem e o que não dizem",
        corpo=(
            "São os dois indicadores que geram quase todos os alertas que você "
            "recebe.\n\n"

            "<b>RSI</b> — um número de 0 a 100 que compara o tamanho das altas "
            "recentes com o das quedas recentes.\n"
            "• acima de <b>70</b>: subiu muito e rápido, chamam de "
            "\"sobrecomprado\"\n"
            "• abaixo de <b>30</b>: caiu muito e rápido, \"sobrevendido\"\n"
            "• entre 40 e 60: não diz nada, é ruído\n\n"

            "<b>Cuidado com o nome.</b> \"Sobrecomprado\" soa como \"vai cair "
            "agora\". Não é. Significa apenas que subiu bastante. Em uma alta "
            "forte o RSI fica acima de 70 por semanas, e quem vendeu no "
            "primeiro dia perdeu o resto.\n\n"

            "<b>MACD</b> — a distância entre duas médias, comparada com a "
            "média dessa própria distância. Quando cruza para cima, seria "
            "sinal de alta.\n\n"

            "Neste programa o MACD é lido <b>ao contrário</b>. No teste de dois "
            "anos ele apontou o lado errado em 53% dos casos, nas duas metades "
            "do período. Invertido, ele acerta. É por isso que os seus alertas "
            "às vezes dizem <code>[lido ao contrario]</code>.\n\n"

            "O RSI foi o único que sobreviveu ao teste honesto: 53,0% na "
            "primeira metade, 50,7% na segunda. Por isso ele tem o maior peso "
            "(0,60) e é a regra que mais dispara os seus alertas.\n\n"

            "Repare no tamanho desse número. <b>50,7%</b>. O melhor indicador "
            "deste programa acerta pouco mais que jogar uma moeda."
        ),
    ),
    Aula(
        numero=4,
        titulo="Por que indicador falha, e por que acertar ≠ ganhar",
        corpo=(
            "Esta é a aula mais importante, e a que quase ninguém dá.\n\n"

            "<b>Todo indicador olha para trás.</b> RSI, MACD, médias — todos "
            "são contas feitas com preços que já aconteceram. Nenhum deles "
            "sabe o que vem. Eles descrevem o passado recente de um jeito "
            "compacto, e só.\n\n"

            "Se bastasse calcular RSI para ganhar dinheiro, todo mundo "
            "calcularia — e aí não funcionaria mais, porque o preço já "
            "embutiria a conta.\n\n"

            "<b>Agora o número que você precisa levar para a vida:</b>\n\n"

            "Depois de ajustar as regras deste programa com dois anos de "
            "dados, a taxa de acerto subiu. Sinais fortes passaram a acertar "
            "51,9% em uma hora, contra 50,8% dos fracos. Melhorou.\n\n"

            "E o dinheiro <b>piorou</b>. O movimento médio a favor do sinal, "
            "por operação:\n"
            "• +1h: <b>−0,008%</b>\n"
            "• +24h: <b>−0,082%</b>\n"
            "• +7d: <b>−0,128%</b>\n\n"

            "Todos negativos. <b>As regras acertam a direção mais vezes e "
            "perdem mais dinheiro.</b>\n\n"

            "Como? Muitos acertos pequenos e poucas perdas grandes. Você "
            "ganha 0,5% dez vezes e perde 6% duas vezes. O placar de acertos "
            "fica lindo e a conta encolhe.\n\n"

            "É por isso que <b>este programa não é sinal de compra</b> e nunca "
            "vai ser. Ele é um instrumento para você estudar o mercado com "
            "números em vez de achismo.\n\n"

            "Quando vir qualquer pessoa vendendo \"método com 70% de acerto\", "
            "faça uma única pergunta: <i>e quanto ganha por operação?</i>"
        ),
    ),
    Aula(
        numero=5,
        titulo="Risco, taxas e expectativa",
        corpo=(
            "Três coisas que decidem o resultado mais que qualquer indicador.\n\n"

            "<b>1. Taxa.</b> Comprar e vender custa cerca de 0,1% no total. "
            "Parece nada. Compare com a lista da aula anterior: o movimento "
            "médio por operação era de −0,008% a −0,128%. <b>A taxa sozinha é "
            "maior que o resultado inteiro</b>, várias vezes. Quem opera todo "
            "dia paga a corretora com o próprio capital.\n\n"

            "<b>2. Risco não é uma coisa só.</b> A nota de risco das moedas "
            "novas que você recebe responde \"isso é um golpe?\" — olha "
            "liquidez, idade, tamanho, em quantas corretoras está listada.\n\n"

            "Ela <b>não</b> responde \"é hora de entrar?\". Uma moeda grande e "
            "antiga tira nota baixa mesmo tendo subido 1000% na semana. Foi "
            "exatamente o que aconteceu aqui em 09/08: uma moeda com +1075% em "
            "7 dias saiu etiquetada como \"risco baixo\".\n\n"

            "Hoje existe um <b>piso</b>: variação de ±150% em 7 dias força "
            "nota mínima de risco alto. Mas guarde a ideia — comprar depois de "
            "uma alta de 200% é comprar o topo, por mais sólida que a moeda "
            "seja.\n\n"

            "<b>3. Expectativa.</b> É a única conta que importa:\n\n"

            "<code>(quanto ganha quando acerta × quantas vezes acerta)\n"
            "− (quanto perde quando erra × quantas vezes erra)\n"
            "− taxas</code>\n\n"

            "Taxa de acerto é só um dos quatro pedaços. Um método que acerta "
            "40% das vezes mas ganha 3 quando acerta e perde 1 quando erra é "
            "muito melhor que um que acerta 60% ganhando 1 e perdendo 1.\n\n"

            "<b>Você terminou o currículo.</b> Se levar uma frase só, que seja "
            "esta: <i>taxa de acerto alta com expectativa negativa é o "
            "resultado mais comum e mais enganoso que existe</i> — e este "
            "programa é a prova viva, medida nos próprios dados dele."
        ),
        usa_ancora=False,
    ),
)

TOTAL = len(AULAS)


def aula(numero: int) -> Aula | None:
    for item in AULAS:
        if item.numero == numero:
            return item
    return None


# ----------------------------------------------------------------------------
# Nivel do aluno
# ----------------------------------------------------------------------------

def nivel(conexao: sqlite3.Connection) -> int:
    """Em qual aula o aluno esta. Comeca em 1 e nunca passa do total."""
    valor = banco_rastreador.ler_estado(conexao, CHAVE_NIVEL)
    try:
        return min(max(int(valor), 1), TOTAL) if valor else 1
    except ValueError:
        return 1


def avancar(conexao: sqlite3.Connection) -> int:
    """Sobe um degrau e devolve o novo nivel. No ultimo, fica onde esta."""
    novo = min(nivel(conexao) + 1, TOTAL)
    banco_rastreador.gravar_estado(conexao, CHAVE_NIVEL, str(novo))
    return novo


def concluiu(conexao: sqlite3.Connection) -> bool:
    return nivel(conexao) >= TOTAL


# ----------------------------------------------------------------------------
# Texto
# ----------------------------------------------------------------------------

def _ancora(conexao: sqlite3.Connection, agora: datetime) -> str | None:
    """Um alerta real e recente, para a aula falar do caso de hoje.

    Sem alerta recente a aula sai igual, so sem o exemplo. Conceito preso a um
    exemplo inventado ensina menos que conceito sozinho.
    """
    limite = (agora - timedelta(hours=ANCORA_IDADE_MAXIMA_HORAS)).isoformat()
    linha = conexao.execute(
        """SELECT * FROM alertas
           WHERE origem = 'sinal' AND momento >= ?
           ORDER BY momento DESC LIMIT 1""",
        (limite,),
    ).fetchone()
    if not linha:
        return None

    alerta = banco_rastreador.montar(linha)
    partes = [
        "\U0001F4CC <b>No seu caso, hoje</b>",
        f"{escape(alerta.ativo)} a <code>{formato.preco(alerta.preco)}</code> — "
        f"o programa apontou {escape(alerta.direcao)}.",
    ]
    motivos = alerta.detalhes.get("motivos") or []
    partes.extend(f"• {escape(str(motivo))}" for motivo in motivos)
    return "\n".join(partes)


def texto(
    conexao: sqlite3.Connection,
    numero: int,
    agora: datetime | None = None,
) -> str | None:
    """A aula montada, com o exemplo do dia quando houver."""
    item = aula(numero)
    if item is None:
        return None

    partes = [
        f"\U0001F4D8 <b>Aula {item.numero} de {TOTAL}</b> — {item.titulo}",
        "",
        item.corpo,
    ]

    if item.usa_ancora:
        exemplo = _ancora(conexao, agora or datetime.now(timezone.utc))
        if exemplo:
            partes += ["", "———", "", exemplo]

    return "\n".join(partes)


def indice(conexao: sqlite3.Connection) -> str:
    """As cinco aulas, com o degrau atual marcado."""
    atual = nivel(conexao)
    linhas = ["\U0001F4DA <b>As cinco aulas</b>", ""]
    for item in AULAS:
        if item.numero < atual:
            marca = "✅"
        elif item.numero == atual:
            marca = "\U0001F449"
        else:
            marca = "\U0001F512"
        linhas.append(f"{marca} <b>{item.numero}.</b> {escape(item.titulo)}")

    linhas += [
        "",
        "<b>/aula</b> abre a que está marcada.",
        "Cada uma destrava a seguinte — na ordem, porque cada uma usa a anterior.",
    ]
    return "\n".join(linhas)
