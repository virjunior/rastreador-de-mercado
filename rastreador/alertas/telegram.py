"""Envio das mensagens pelo bot do Telegram.

A API e uma URL simples: https://api.telegram.org/bot<TOKEN>/<metodo>. Nao ha
biblioteca envolvida, so requests.

O token e o chat_id vem do .env, nunca do config.yaml. Falha de envio nunca
derruba a rodada: o alerta continua com enviado = 0 e sai na proxima tentativa.

`chamar` e `fatiar` sao publicas de proposito: o bot professor (pasta
professor/, etapa 11) usa as duas. E a mesma API do Telegram, so mudam os
metodos chamados. A dependencia so anda num sentido: professor importa daqui,
daqui nunca se importa nada de la.
"""

from __future__ import annotations

import logging
from typing import Any

import requests

log = logging.getLogger(__name__)

BASE = "https://api.telegram.org/bot{token}/{metodo}"
LIMITE_MENSAGEM = 4000  # o teto real e 4096; a folga evita erro por pouco


class ErroTelegram(Exception):
    """A API respondeu, mas recusou o pedido (token errado, chat errado...)."""


def chamar(token: str, metodo: str, limite_segundos: int = 20, **parametros) -> Any:
    """O 'result' muda de forma conforme o metodo: getMe devolve dicionario,
    getUpdates devolve lista. Devolvemos como veio.

    `limite_segundos` e o limite da conexao HTTP, nao um parametro do Telegram.
    Tem nome proprio porque o getUpdates tem um parametro `timeout` que e outra
    coisa: quanto tempo o Telegram segura a resposta esperando novidade. Esse
    vai em **parametros, e o limite HTTP precisa ser maior que ele.
    """
    resposta = requests.post(
        BASE.format(token=token, metodo=metodo),
        data=parametros,
        timeout=limite_segundos,
    )
    corpo = resposta.json()
    if not corpo.get("ok"):
        raise ErroTelegram(
            f"{metodo}: {corpo.get('description', 'resposta sem descricao')}"
        )
    return corpo.get("result")


def testar_token(token: str) -> dict:
    """Devolve os dados do bot. Serve para conferir se o token vale."""
    return chamar(token, "getMe") or {}


def descobrir_chat_id(token: str) -> str | None:
    """Le as mensagens recentes recebidas pelo bot e devolve o chat de quem falou.

    So funciona depois que voce mandar alguma mensagem para o bot, e apenas
    enquanto ela ainda estiver na fila do Telegram (cerca de 24h).
    """
    for atualizacao in reversed(chamar(token, "getUpdates") or []):
        mensagem = (
            atualizacao.get("message")
            or atualizacao.get("channel_post")
            or {}
        )
        chat = mensagem.get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
    return None


def fatiar(texto: str) -> list[str]:
    """Quebra em pedacos que cabem numa mensagem, sempre em quebra de linha."""
    if len(texto) <= LIMITE_MENSAGEM:
        return [texto]

    pedacos: list[str] = []
    atual = ""
    for linha in texto.splitlines(keepends=True):
        if len(atual) + len(linha) > LIMITE_MENSAGEM and atual:
            pedacos.append(atual)
            atual = ""
        atual += linha
    if atual:
        pedacos.append(atual)
    return pedacos


def enviar(token: str, chat_id: str, texto: str) -> bool:
    """Manda o texto. Devolve False em vez de estourar: envio nao para a rodada."""
    try:
        for pedaco in fatiar(texto):
            chamar(
                token,
                "sendMessage",
                chat_id=chat_id,
                text=pedaco,
                parse_mode="HTML",
                disable_web_page_preview="true",
            )
        return True
    except (ErroTelegram, requests.RequestException) as erro:
        log.warning("Falha ao enviar no Telegram: %s", erro)
        return False
