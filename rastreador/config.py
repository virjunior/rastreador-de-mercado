"""Leitura do config.yaml e das variaveis secretas do .env."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import timezone, tzinfo
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
CAMINHO_CONFIG = RAIZ / "config.yaml"


@dataclass(frozen=True)
class Segredos:
    """Valores que vem do .env e nunca aparecem no config.yaml."""

    telegram_token: str | None
    telegram_chat_id: str | None
    coingecko_api_key: str | None

    @property
    def telegram_pronto(self) -> bool:
        return bool(self.telegram_token and self.telegram_chat_id)


def carregar(caminho: Path | str | None = None) -> dict[str, Any]:
    """Le o config.yaml e devolve o conteudo como dicionario."""
    caminho = Path(caminho) if caminho else CAMINHO_CONFIG
    if not caminho.exists():
        raise FileNotFoundError(f"config.yaml nao encontrado em {caminho}")
    with caminho.open(encoding="utf-8") as arquivo:
        return yaml.safe_load(arquivo) or {}


def carregar_segredos() -> Segredos:
    """Le o .env da raiz do projeto. Ausencia de arquivo nao e erro.

    Com override: o modo continuo fica horas aberto, e preencher o token no .env
    com o programa rodando precisa valer na rodada seguinte.
    """
    load_dotenv(RAIZ / ".env", override=True)
    return Segredos(
        telegram_token=os.getenv("TELEGRAM_TOKEN") or None,
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID") or None,
        coingecko_api_key=os.getenv("COINGECKO_API_KEY") or None,
    )


def buscar(config: dict[str, Any], caminho: str, padrao: Any = None) -> Any:
    """Le um valor aninhado do config usando ponto: buscar(cfg, "sinais.rsi.periodo")."""
    atual: Any = config
    for parte in caminho.split("."):
        if not isinstance(atual, dict) or parte not in atual:
            return padrao
        atual = atual[parte]
    return atual


def fuso(config: dict[str, Any]) -> tzinfo:
    """Fuso de `geral.fuso_horario`.

    Horario que o usuario le ou escreve no config (silencio noturno, hora do
    placar) e sempre o do relogio dele; o que o programa guarda e sempre UTC.
    """
    nome = str(buscar(config, "geral.fuso_horario", "UTC"))
    try:
        return ZoneInfo(nome)
    except Exception:
        logging.getLogger(__name__).warning(
            "Fuso '%s' desconhecido; usando UTC", nome
        )
        return timezone.utc


def configurar_log(config: dict[str, Any] | None = None) -> None:
    """Liga o log no console e no arquivo logs/rastreador.log."""
    nivel = buscar(config or {}, "geral.log_nivel", "INFO")
    pasta = RAIZ / "logs"
    pasta.mkdir(exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, str(nivel).upper(), logging.INFO),
        format="%(asctime)s  %(levelname)-7s %(name)s  %(message)s",
        datefmt="%d/%m %H:%M:%S",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(pasta / "rastreador.log", encoding="utf-8"),
        ],
    )
    # ccxt e yfinance sao barulhentos demais no nivel INFO
    for ruidoso in ("ccxt", "yfinance", "peewee", "urllib3"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)
