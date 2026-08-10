"""A volta do quiz: o que aconteceu com o preco, e o que dava para aprender.

Metade do trabalho ja existia. A conferencia do rastreador busca o preco no
INSTANTE alvo (momento do alerta + a janela) e grava o veredito - nao e o preco
de agora. Aqui so se le o que ela gravou; nenhuma chamada de rede acontece
neste modulo.

O julgamento do aluno e feito com a mesma funcao que julga o programa
(conferencia.julgar), com a mesma faixa neutra. Se fossem contas diferentes, o
placar "aluno x programa" da 11d estaria comparando coisas distintas.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from html import escape

from professor import banco
from professor import telegram as conversa
from professor.botoes import ROTULO
from rastreador.alertas import filtro, formato
from rastreador.config import buscar, fuso
from rastreador.historico import banco as banco_rastreador
from rastreador.historico import conferencia

log = logging.getLogger(__name__)

# O palpite do aluno traduzido para a mesma linguagem do alerta
DIRECAO = {"sobe": "ALTA", "cai": "BAIXA"}

PASSOU = "passou"

CERTO, ERRADO, PARADO = "✅", "❌", "➖"

# Taxa de ida e volta de uma corretora tipica. Nao e cobrada de ninguem aqui -
# a carteira de papel e a etapa 11f - mas e a referencia do aviso: acertar a
# direcao e ganhar dinheiro sao coisas diferentes.
TAXA_IDA_E_VOLTA_PCT = 0.1

# O aviso sai quando a taxa comeria esta fatia do movimento, em porcentagem.
#
# CUIDADO: a primeira versao disparava por valor absoluto ("moveu menos de 1%")
# e era codigo morto. A faixa neutra de 24h e 2%, entao todo movimento pequeno
# o bastante para o aviso ja tinha virado "neutro" antes de chegar aqui. Regra
# relativa funciona em qualquer janela: com 3%, o aviso sai quando o preco
# andou ate ~3,3%.
FATIA_MINIMA_DA_TAXA_PCT = 3.0


def julgar_aluno(palpite: str, variacao_pct: float, faixa_neutra_pct: float) -> str:
    """Acerto, erro, neutro - ou 'passou', se a resposta foi "nao faco ideia".

    Passar nao e erro. Em mercado, "nao sei" e resposta legitima, e contar isso
    como erro ensinaria a chutar.
    """
    direcao = DIRECAO.get(palpite)
    if direcao is None:
        return PASSOU
    return conferencia.julgar(direcao, variacao_pct, faixa_neutra_pct)


def _marca(veredito: str) -> str:
    if veredito == banco_rastreador.ACERTO:
        return CERTO
    if veredito == banco_rastreador.ERRO:
        return ERRADO
    return PARADO


def _explicacao(
    veredito_aluno: str,
    veredito_programa: str,
    variacao_pct: float,
    faixa: float,
    palpite: str = "",
) -> list[str]:
    """As linhas de aula. Uma situacao de cada vez, sem empilhar conselho."""
    if veredito_aluno == banco_rastreador.NEUTRO:
        return [
            f"O preço andou {abs(variacao_pct):.2f}%, menos que os {faixa:.1f}% "
            "que contam como movimento nessa janela. Nem acerto nem erro — "
            "ficou praticamente parado.",
            "",
            "Faixa neutra existe para o placar não premiar ruído: sem ela, "
            "0,1% de oscilação viraria \"acerto\" e o placar mentiria para você.",
        ]

    if veredito_aluno == PASSOU:
        return [
            "Você passou essa — e passar é melhor que chutar. \"Não sei\" é "
            "resposta legítima; quem chuta em tudo aprende a confiar em palpite.",
            "",
            f"Para constar: o preço {'subiu' if variacao_pct > 0 else 'caiu'} "
            f"{abs(variacao_pct):.2f}%.",
        ]

    acertou = veredito_aluno == banco_rastreador.ACERTO
    programa_acertou = veredito_programa == banco_rastreador.ACERTO

    if acertou and not programa_acertou:
        linhas = ["Você leu melhor que o programa desta vez."]
    elif acertou:
        linhas = ["Vocês dois acertaram."]
    elif programa_acertou:
        linhas = ["O programa acertou e você não. Vale olhar o motivo dele "
                  "acima e ver o que ele viu."]
    else:
        linhas = ["Ninguém acertou essa — o que é mais comum do que parece. "
                  "O placar deste programa vive perto de 50%."]

    # O achado central do backtest deste projeto, lembrado quando cabe
    fatia = TAXA_IDA_E_VOLTA_PCT / abs(variacao_pct) * 100 if variacao_pct else 100.0
    if acertou and fatia >= FATIA_MINIMA_DA_TAXA_PCT:
        linhas += [
            "",
            f"⚠ Acertou a direção, mas o preço andou só {abs(variacao_pct):.2f}%. "
            f"A taxa de corretora (~{TAXA_IDA_E_VOLTA_PCT}% ida e volta) comeria "
            f"{fatia:.0f}% de um resultado desse tamanho.",
            "",
            "Acertar a direção e ganhar dinheiro são coisas diferentes. O "
            "backtest deste programa acertou mais vezes depois de ajustado — "
            "e mesmo assim perdeu mais dinheiro.",
        ]

    # Acertar a queda nao vira dinheiro para quem so compra. Dizer "seu ganho"
    # aqui ensinaria errado justo quem esta comecando.
    if acertou and palpite == "cai":
        linhas += [
            "",
            "Só que acertar uma <b>queda</b> não vira lucro sozinho: para ganhar "
            "com preço caindo é preciso já ter a moeda e vender antes, ou operar "
            "vendido — que é mais complicado e mais arriscado. Quem só compra, "
            "acertar a queda serve para <i>não</i> comprar.",
        ]

    return linhas


def texto(linha: sqlite3.Row, config: dict, fuso_local=timezone.utc) -> str:
    """A devolutiva de um palpite."""
    faixa = conferencia.faixa_neutra(config, int(linha["janela_horas"]))
    variacao = float(linha["variacao_pct"])
    veredito_aluno = julgar_aluno(linha["palpite"], variacao, faixa)
    veredito_programa = linha["veredito"]

    perguntado = datetime.fromisoformat(linha["perguntado_em"])
    if perguntado.tzinfo is None:
        perguntado = perguntado.replace(tzinfo=timezone.utc)

    partes = [
        f"\U0001F4CA <b>Resultado</b> — {escape(linha['ativo'])}",
        "",
        f"Quando perguntei: <code>{formato.preco(linha['preco'])}</code>",
        f"{int(linha['janela_horas'])}h depois:   "
        f"<code>{formato.preco(linha['preco_depois'])}</code>   "
        f"(<b>{variacao:+.2f}%</b>)",
        "",
        f"Você disse: {ROTULO.get(linha['palpite'], linha['palpite'])}  "
        f"{_marca(veredito_aluno) if veredito_aluno != PASSOU else PARADO}",
        f"O programa: {escape(linha['direcao'])}  {_marca(veredito_programa)}",
        "",
    ]

    motivos = (json.loads(linha["detalhes"] or "{}") or {}).get("motivos") or []
    if motivos:
        partes.extend(f"• {escape(str(motivo))}" for motivo in motivos)
        partes.append("")

    partes.extend(_explicacao(
        veredito_aluno, veredito_programa, variacao, faixa, linha["palpite"]
    ))
    partes += [
        "",
        f"<i>Perguntei em {perguntado.astimezone(fuso_local):%d/%m às %H:%M}  //  "
        f"alerta #{linha['alerta_id']}</i>",
    ]
    return "\n".join(partes)


def entregar_pendentes(
    conexao: sqlite3.Connection,
    token: str,
    chat_id: str,
    config: dict,
    agora: datetime | None = None,
) -> int:
    """Manda os resultados que ja podem ser dados. Devolve quantos sairam.

    Silencio noturno segura a fila em vez de descartar: o resultado nao envelhece
    como o alerta envelhece - saber o que aconteceu ontem continua util de manha.
    """
    agora = agora or datetime.now(timezone.utc)
    if not buscar(config, "professor.ativo", True):
        return 0
    if not buscar(config, "professor.devolutiva.ativo", True):
        return 0
    if filtro.em_silencio(config, agora):
        return 0

    teto = int(buscar(config, "professor.devolutiva.maximo_por_rodada", 5))
    pendentes = banco.pendentes_de_resultado(conexao)[:teto]
    if not pendentes:
        return 0

    fuso_local = fuso(config)
    enviados = 0
    for linha in pendentes:
        if conversa.enviar(token, chat_id, texto(linha, config, fuso_local)) is None:
            continue  # fica na fila para a proxima volta
        banco.marcar_resultado_enviado(conexao, linha["palpite_id"])
        enviados += 1

    if enviados:
        log.info("Devolutiva: %d resultados entregues", enviados)
    return enviados
