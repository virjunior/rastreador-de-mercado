"""Indice de medo e ganancia do mercado cripto (alternative.me).

Escala de 0 a 100: perto de 0 e medo extremo, perto de 100 e ganancia extrema.
Fonte gratuita e sem chave de API.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests

from rastreador.config import buscar

log = logging.getLogger(__name__)

URL = "https://api.alternative.me/fng/"
TEMPO_LIMITE = 15

TRADUCAO = {
    "Extreme Fear": "Medo extremo",
    "Fear": "Medo",
    "Neutral": "Neutro",
    "Greed": "Ganancia",
    "Extreme Greed": "Ganancia extrema",
}


@dataclass(frozen=True)
class MedoGanancia:
    valor: int
    classificacao: str
    data: datetime
    valor_ontem: int | None = None

    @property
    def variacao(self) -> int | None:
        if self.valor_ontem is None:
            return None
        return self.valor - self.valor_ontem

    def em_extremo(self, abaixo_de: int, acima_de: int) -> str | None:
        """Devolve 'medo', 'ganancia' ou None."""
        if self.valor <= abaixo_de:
            return "medo"
        if self.valor >= acima_de:
            return "ganancia"
        return None


def buscar_indice(dias: int = 2) -> MedoGanancia:
    """Le o indice mais recente (e o do dia anterior, para saber a tendencia)."""
    resposta = requests.get(URL, params={"limit": dias, "format": "json"}, timeout=TEMPO_LIMITE)
    resposta.raise_for_status()
    registros = resposta.json().get("data") or []
    if not registros:
        raise ValueError("alternative.me devolveu resposta vazia")

    atual = registros[0]
    anterior = registros[1] if len(registros) > 1 else None
    bruta = atual.get("value_classification", "")
    return MedoGanancia(
        valor=int(atual["value"]),
        classificacao=TRADUCAO.get(bruta, bruta),
        data=datetime.fromtimestamp(int(atual["timestamp"]), tz=timezone.utc),
        valor_ontem=int(anterior["value"]) if anterior else None,
    )


def coletar(config: dict[str, Any]) -> MedoGanancia | None:
    """Le o indice se estiver ligado no config. Falha aqui nao derruba a rodada."""
    if not buscar(config, "sentimento.medo_ganancia.ativo", False):
        log.info("Indice de medo e ganancia desligado no config.")
        return None
    try:
        indice = buscar_indice()
    except Exception as erro:
        log.warning("Falha ao ler o indice de medo e ganancia: %s", erro)
        return None
    log.info("Medo e ganancia: %d (%s)", indice.valor, indice.classificacao)
    return indice
