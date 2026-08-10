"""O que fazer com cada clique de botao e cada frase digitada.

Por enquanto o professor entende o botao do quiz e um punhado de comandos. A
devolutiva de 24h, o placar do aluno e as aulas entram por cima disto.
"""

from __future__ import annotations

import logging
import sqlite3

from professor import banco, botoes, placar, quiz
from professor import telegram as conversa
from professor.config import Segredos
from rastreador.alertas import formato

log = logging.getLogger(__name__)

AJUDA = (
    "Eu sou o professor do rastreador.\n\n"
    "Uma vez por dia eu pego um alerta de verdade e pergunto para onde "
    "<b>você</b> acha que o preço vai. Seu palpite fica guardado, e depois eu "
    "volto com o que aconteceu — e com a explicação.\n\n"
    "Palpite registrado <b>antes</b> do resultado é o que separa estudar de "
    "achar que sabia depois que já aconteceu.\n\n"
    "<b>/quiz</b> — perguntar agora, sem esperar a hora\n"
    "<b>/placar</b> — como você está indo, contra o programa e contra o mercado\n"
    "<b>/ajuda</b> — este texto"
)

NAO_ENTENDI = (
    "Ainda não sei conversar — por enquanto eu entendo os botões do quiz e "
    "poucos comandos.\n"
    "Digite /ajuda para ver o que já funciona."
)

AVISO = {
    banco.JA_RESPONDIDO: "Você já respondeu essa. O palpite vale só uma vez.",
    banco.INEXISTENTE: "Essa pergunta não está mais no caderno.",
    banco.INVALIDO: "Não entendi esse botão.",
}


def _tratar_clique(
    conexao: sqlite3.Connection,
    token: str,
    config: dict,
    clique: conversa.Clique,
) -> None:
    lido = botoes.ler_palpite(clique.dado)
    if lido is None:
        conversa.confirmar_clique(token, clique.resposta_id, AVISO[banco.INVALIDO])
        log.warning("Botao desconhecido: %r", clique.dado)
        return

    palpite_id, escolha = lido
    situacao = banco.responder(conexao, palpite_id, escolha)

    if situacao != banco.GRAVADO:
        conversa.confirmar_clique(token, clique.resposta_id, AVISO[situacao])
        return

    conversa.confirmar_clique(
        token, clique.resposta_id, f"Anotado: {botoes.ROTULO[escolha]}."
    )
    # Botao respondido some da tela: palpite so vale antes do resultado
    if clique.mensagem_id:
        conversa.remover_botoes(token, clique.chat_id, clique.mensagem_id)
    log.info("Palpite %d: %s", palpite_id, escolha)

    # A aula so pode vir DEPOIS do palpite estar gravado. Antes, ela ancoraria
    # a resposta: bastaria copiar o programa. Depois, nao contamina nada -
    # o banco ja nao aceita troca.
    alerta = banco.alerta_do_palpite(conexao, palpite_id)
    if alerta is None:
        return
    revelacao = quiz.aposta(alerta, config)
    if revelacao:
        conversa.enviar(token, clique.chat_id, revelacao)


def _tratar_frase(
    conexao: sqlite3.Connection,
    token: str,
    config: dict,
    frase: conversa.Frase,
) -> None:
    # "/ajuda@MeuBot" e como o Telegram manda comando dentro de grupo
    comando = frase.texto.split()[0].lower().split("@")[0] if frase.texto else ""

    if comando in ("/start", "/ajuda", "/help"):
        conversa.enviar(token, frase.chat_id, AJUDA)
    elif comando == "/quiz":
        # Sob demanda nao gasta a pergunta do dia: a marca no banco nao e tocada
        if quiz.perguntar(conexao, token, frase.chat_id, config) is None:
            conversa.enviar(token, frase.chat_id, quiz.SEM_ALERTA)
    elif comando == "/placar":
        conversa.enviar(
            token, frase.chat_id, formato.placar(placar.texto(conexao, config))
        )
    else:
        conversa.enviar(token, frase.chat_id, NAO_ENTENDI)


def uma_rodada(
    conexao: sqlite3.Connection,
    segredos: Segredos,
    config: dict,
    espera: int = 25,
) -> int:
    """Escuta uma vez e trata o que chegou. Devolve quantos eventos vieram.

    Se um evento estourar, o laco segue e o offset anda mesmo assim: perder um
    clique e melhor do que travar a fila repetindo o mesmo erro para sempre.
    """
    token = segredos.token
    desde = banco.ultimo_update(conexao)
    eventos, ultimo = conversa.ouvir(token, desde, espera)

    for evento in eventos:
        try:
            if isinstance(evento, conversa.Clique):
                _tratar_clique(conexao, token, config, evento)
            else:
                _tratar_frase(conexao, token, config, evento)
        except Exception:
            log.exception("Falha ao tratar %r", evento)

    if ultimo is not None and ultimo != desde:
        banco.guardar_update(conexao, ultimo)
    return len(eventos)
