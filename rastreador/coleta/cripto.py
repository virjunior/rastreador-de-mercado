"""Coleta de precos de criptomoedas via ccxt (padrao: Binance)."""

from __future__ import annotations

import logging
from typing import Any

import ccxt
import pandas as pd

from rastreador.config import buscar

log = logging.getLogger(__name__)

# Pares que aparecem no topo do volume mas nao servem para analise tecnica:
# stablecoins (nao oscilam) e tokens alavancados (derivativos sinteticos).
MOEDAS_ESTAVEIS = {
    "USDT", "USDC", "BUSD", "FDUSD", "TUSD", "DAI", "USDP", "EURI",
    "EUR", "TRY", "BRL", "GBP", "JPY", "AEUR", "USD1", "USDE",
    "RLUSD", "PYUSD", "USDS", "USDD", "GUSD", "LUSD", "FRAX",
}
SUFIXOS_ALAVANCADOS = ("UP", "DOWN", "BULL", "BEAR", "3L", "3S", "5L", "5S")

# Rede de seguranca para stablecoin nova que ainda nao esta na lista acima:
# se o preco variou menos que isso em todo o historico, nao ha o que analisar.
AMPLITUDE_MINIMA_PCT = 1.0


def conectar(exchange_id: str = "binance") -> ccxt.Exchange:
    """Abre a conexao publica com a exchange. Nao usa chave de API."""
    if not hasattr(ccxt, exchange_id):
        raise ValueError(f"Exchange desconhecida no ccxt: {exchange_id}")
    exchange = getattr(ccxt, exchange_id)({"enableRateLimit": True})
    exchange.load_markets()
    return exchange


def _e_par_analisavel(simbolo: str, mercado: dict[str, Any], moeda_cotacao: str) -> bool:
    base, _, cotacao = simbolo.partition("/")
    if cotacao != moeda_cotacao:
        return False
    if base in MOEDAS_ESTAVEIS:
        return False
    if any(base.endswith(sufixo) for sufixo in SUFIXOS_ALAVANCADOS):
        return False
    if not mercado.get("spot", True) or not mercado.get("active", True):
        return False
    return True


def listar_top_por_volume(
    exchange: ccxt.Exchange,
    quantidade: int,
    moeda_cotacao: str = "USDT",
) -> list[str]:
    """Devolve os N pares mais negociados em 24h, ja sem stablecoin e alavancado."""
    if quantidade <= 0:
        return []

    tickers = exchange.fetch_tickers()
    candidatos: list[tuple[str, float]] = []
    for simbolo, ticker in tickers.items():
        mercado = exchange.markets.get(simbolo, {})
        if not _e_par_analisavel(simbolo, mercado, moeda_cotacao):
            continue
        volume = ticker.get("quoteVolume") or 0.0
        if volume:
            candidatos.append((simbolo, float(volume)))

    candidatos.sort(key=lambda item: item[1], reverse=True)
    return [simbolo for simbolo, _ in candidatos[:quantidade]]


def buscar_candles(
    exchange: ccxt.Exchange,
    simbolo: str,
    timeframe: str = "1h",
    limite: int = 200,
) -> pd.DataFrame:
    """Historico de precos de um par, do mais antigo para o mais recente."""
    bruto = exchange.fetch_ohlcv(simbolo, timeframe=timeframe, limit=limite)
    tabela = pd.DataFrame(
        bruto, columns=["data", "abertura", "maxima", "minima", "fechamento", "volume"]
    )
    tabela["data"] = pd.to_datetime(tabela["data"], unit="ms", utc=True)
    return tabela.set_index("data").sort_index()


def coletar(config: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Monta o conjunto de ativos de cripto definido no config e busca o historico.

    A lista fixa entra sempre; o restante vem das maiores por volume.
    """
    if not buscar(config, "ativos.cripto.ativo", False):
        log.info("Coleta de cripto desligada no config.")
        return {}

    exchange_id = buscar(config, "ativos.cripto.exchange", "binance")
    timeframe = buscar(config, "ativos.cripto.timeframe", "1h")
    limite = int(buscar(config, "ativos.cripto.candles", 200))
    fixos: list[str] = list(buscar(config, "ativos.cripto.lista", []) or [])
    quantidade_top = int(buscar(config, "ativos.cripto.top_por_volume", 0))

    exchange = conectar(exchange_id)
    moeda_cotacao = fixos[0].partition("/")[2] if fixos else "USDT"
    top = listar_top_por_volume(exchange, quantidade_top, moeda_cotacao)

    simbolos = list(dict.fromkeys(fixos + top))  # sem repetir, mantendo a ordem
    log.info(
        "%s: %d ativos unicos (%d fixos, %d por volume, %d em comum), candles de %s",
        exchange_id, len(simbolos), len(fixos), len(top),
        len(fixos) + len(top) - len(simbolos), timeframe,
    )

    historico: dict[str, pd.DataFrame] = {}
    for simbolo in simbolos:
        try:
            candles = buscar_candles(exchange, simbolo, timeframe, limite)
        except Exception as erro:  # uma moeda com problema nao derruba a rodada
            log.warning("Falha ao buscar %s: %s", simbolo, erro)
            continue

        if simbolo not in fixos and _amplitude_pct(candles) < AMPLITUDE_MINIMA_PCT:
            log.info("%s descartado: preco praticamente parado (stablecoin)", simbolo)
            continue
        historico[simbolo] = candles
    return historico


def _amplitude_pct(candles: pd.DataFrame) -> float:
    """Distancia entre o menor e o maior preco do historico, em porcentagem."""
    minimo = float(candles["minima"].min())
    maximo = float(candles["maxima"].max())
    return 0.0 if minimo <= 0 else (maximo / minimo - 1) * 100
