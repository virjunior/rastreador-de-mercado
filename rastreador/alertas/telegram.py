"""Envio das mensagens pelo bot do Telegram.

A API e uma URL simples: https://api.telegram.org/bot<TOKEN>/<metodo>. Nao ha
biblioteca envolvida, so requests.

O token e o chat_id vem do .env, nunca do config.yaml. Falha de envio nunca
derruba a rodada: o alerta continua com enviado = 0 e sai na proxima tentativa.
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


def _chamar(token: str, metodo: str, **parametros) -> Any:
    """O 'result' muda de forma conforme o metodo: getMe devolve dicionario,
    getUpdates devolve lista. Devolvemos como veio."""
    resposta = requests.post(
        BASE.format(token=token, metodo=metodo), data=parametros, timeout=20
    )
    corpo = resposta.json()
    if not corpo.get("ok"):
        raise ErroTelegram(
            f"{metodo}: {corpo.get('description', 'resposta sem descricao')}"
        )
    return corpo.get("result")


def testar_token(token: str) -> dict:
    """Devolve os dados do bot. Serve para conferir se o token vale."""
    return _chamar(token, "getMe") or {}


def descobrir_chat_id(token: str) -> str | None:
    """Le as mensagens recentes recebidas pelo bot e devolve o chat de quem falou.

    So funciona depois que voce mandar alguma mensagem para o bot, e apenas
    enquanto ela ainda estiver na fila do Telegram (cerca de 24h).
    """
    for atualizacao in reversed(_chamar(token, "getUpdates") or []):
        mensagem = (
            atualizacao.get("message")
            or atualizacao.get("channel_post")
            or {}
        )
        chat = mensagem.get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
    return None


def _fatiar(texto: str) -> list[str]:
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
        for pedaco in _fatiar(texto):
            _chamar(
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
