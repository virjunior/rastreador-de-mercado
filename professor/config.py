"""Segredos do professor, lidos do mesmo .env.

Token proprio, porque sao dois bots. O chat_id, ao contrario do token, e o
mesmo dos alertas: numa conversa privada o id do chat e o id da PESSOA, nao do
bot. Ainda assim da para separar em TELEGRAM_PROFESSOR_CHAT_ID se um dia as
aulas forem para outro lugar (um grupo, por exemplo).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from rastreador.config import RAIZ


@dataclass(frozen=True)
class Segredos:
    token: str | None
    chat_id: str | None

    @property
    def pronto(self) -> bool:
        return bool(self.token and self.chat_id)


def carregar_segredos() -> Segredos:
    """Le o .env da raiz. Ausencia de arquivo nao e erro.

    Com override pelo mesmo motivo do rastreador: o professor fica horas
    aberto, e preencher o token com ele rodando precisa valer na volta
    seguinte do laco.
    """
    load_dotenv(RAIZ / ".env", override=True)
    return Segredos(
        token=os.getenv("TELEGRAM_PROFESSOR_TOKEN") or None,
        chat_id=(
            os.getenv("TELEGRAM_PROFESSOR_CHAT_ID")
            or os.getenv("TELEGRAM_CHAT_ID")
            or None
        ),
    )
