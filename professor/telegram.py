"""Conversa de mao dupla: o professor tambem escuta.

O bot dos alertas so fala. Este aqui precisa receber o clique nos botoes do
quiz, e isso e o metodo getUpdates, que tem uma regra dura:

    **um getUpdates por token de cada vez.**

E a razao principal de o professor ter bot proprio: assim ele nunca briga com
o bot dos alertas, e o scripts/testar_telegram.py continua funcionando com o
rodar.bat aberto. Duas copias do PROFESSOR abertas ao mesmo tempo, essas sim,
brigam - e o erro fica claro em ConflitoDeEscuta.

Envio e fatiamento sao reaproveitados de rastreador.alertas.telegram: e a
mesma API, so mudam os metodos usados.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import requests

from rastreador.alertas.telegram import ErroTelegram, chamar, fatiar

log = logging.getLogger(__name__)

# O Telegram recusa callback_data acima disso. Nao e caractere: e byte.
LIMITE_DADO = 64


class ConflitoDeEscuta(ErroTelegram):
    """Outro programa esta escutando com o mesmo token.

    O Telegram entrega cada atualizacao para um escutador so, sem dizer qual.
    Com dois abertos, metade dos cliques some.
    """


@dataclass(frozen=True)
class Clique:
    """Alguem apertou um botao de uma mensagem."""

    dado: str            # o que estava colado no botao (callback_data)
    resposta_id: str     # so serve para o answerCallbackQuery
    chat_id: str
    mensagem_id: int | None


@dataclass(frozen=True)
class Frase:
    """Alguem digitou alguma coisa."""

    texto: str
    chat_id: str


Evento = Clique | Frase


# ----------------------------------------------------------------------------
# Falar
# ----------------------------------------------------------------------------

def teclado(botoes: list[tuple[str, str]]) -> str:
    """Monta o inline_keyboard com um botao por linha.

    Lado a lado eles ficam estreitos demais para o polegar, e errar o botao do
    palpite estraga justamente o dado que a etapa 11 existe para coletar.
    """
    for _, dado in botoes:
        if len(dado.encode("utf-8")) > LIMITE_DADO:
            raise ValueError(
                f"callback_data passa de {LIMITE_DADO} bytes: {dado!r}"
            )
    return json.dumps(
        {"inline_keyboard": [[{"text": r, "callback_data": d}] for r, d in botoes]}
    )


def enviar(
    token: str,
    chat_id: str,
    texto: str,
    botoes: list[tuple[str, str]] | None = None,
) -> int | None:
    """Manda o texto e devolve o id da mensagem, ou None se falhou.

    O id importa: e por ele que os botoes sao apagados depois de respondidos.
    Texto longo vira varias mensagens, e os botoes vao so na ultima.
    """
    pedacos = fatiar(texto)
    try:
        ultima: Any = None
        for indice, pedaco in enumerate(pedacos):
            extra: dict[str, Any] = {}
            if botoes and indice == len(pedacos) - 1:
                extra["reply_markup"] = teclado(botoes)
            ultima = chamar(
                token, "sendMessage",
                chat_id=chat_id, text=pedaco, parse_mode="HTML",
                disable_web_page_preview="true", **extra,
            )
        return int(ultima["message_id"]) if ultima else None
    except (ErroTelegram, requests.RequestException) as erro:
        log.warning("Falha ao enviar no Telegram do professor: %s", erro)
        return None


def confirmar_clique(token: str, resposta_id: str, aviso: str | None = None) -> bool:
    """Responde ao clique. Sem isso o botao fica com o reloginho girando.

    O `aviso` aparece como um balaozinho no topo da tela do celular e some
    sozinho - e o "anotado" imediato, antes de qualquer explicacao.
    """
    try:
        chamar(
            token, "answerCallbackQuery",
            callback_query_id=resposta_id, **({"text": aviso} if aviso else {}),
        )
        return True
    except (ErroTelegram, requests.RequestException) as erro:
        log.warning("Nao consegui confirmar o clique: %s", erro)
        return False


def remover_botoes(token: str, chat_id: str, mensagem_id: int) -> bool:
    """Tira os botoes de uma mensagem ja respondida.

    Palpite so vale antes do resultado. O banco ja recusa a troca, mas o botao
    sumir da tela e o que deixa a regra obvia para quem esta lendo.
    """
    try:
        chamar(
            token, "editMessageReplyMarkup",
            chat_id=chat_id, message_id=mensagem_id,
        )
        return True
    except (ErroTelegram, requests.RequestException) as erro:
        log.warning("Nao consegui remover os botoes: %s", erro)
        return False


# ----------------------------------------------------------------------------
# Escutar
# ----------------------------------------------------------------------------

def ouvir(
    token: str,
    desde: int | None = None,
    espera: int = 25,
) -> tuple[list[Evento], int | None]:
    """Busca o que chegou depois do update `desde`.

    `espera` e o long polling: o Telegram segura a conexao ate esse tanto de
    segundos aguardando novidade, em vez de devolver vazio na hora. E o que faz
    o clique ser respondido em um segundo sem ficar martelando a API.

    Devolve os eventos e o id do ultimo update visto - inclusive os que nao
    viraram evento, senao eles voltariam para sempre.
    """
    parametros: dict[str, Any] = {"timeout": espera}
    if desde is not None:
        parametros["offset"] = desde + 1

    try:
        # O limite HTTP tem que ser maior que o long polling, senao a conexao
        # cai justamente quando o Telegram esta segurando a resposta.
        atualizacoes = chamar(
            token, "getUpdates", limite_segundos=espera + 15, **parametros
        ) or []
    except ErroTelegram as erro:
        if "conflict" in str(erro).lower() or "terminated by other" in str(erro).lower():
            raise ConflitoDeEscuta(
                "ja tem outro professor escutando com este token - "
                "feche a outra janela do professor.bat"
            ) from erro
        raise

    eventos: list[Evento] = []
    ultimo = desde
    for atualizacao in atualizacoes:
        ultimo = int(atualizacao["update_id"])
        evento = _traduzir(atualizacao)
        if evento is not None:
            eventos.append(evento)
    return eventos, ultimo


def _traduzir(atualizacao: dict) -> Evento | None:
    """Vira Clique ou Frase. Foto, figurinha e o resto viram None."""
    clique = atualizacao.get("callback_query")
    if clique:
        mensagem = clique.get("message") or {}
        return Clique(
            dado=clique.get("data") or "",
            resposta_id=str(clique.get("id", "")),
            chat_id=str((mensagem.get("chat") or {}).get("id", "")),
            mensagem_id=mensagem.get("message_id"),
        )

    mensagem = atualizacao.get("message") or {}
    texto = mensagem.get("text")
    if texto:
        return Frase(
            texto=texto.strip(),
            chat_id=str((mensagem.get("chat") or {}).get("id", "")),
        )
    return None
