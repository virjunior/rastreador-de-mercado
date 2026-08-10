"""Coleta de acoes da B3, dolar e indices via Yahoo Finance.

Observacao: o yfinance usa uma API nao oficial do Yahoo. E gratuita e costuma
funcionar bem, mas pode mudar sem aviso. Por isso qualquer falha aqui apenas
registra um aviso: a parte de cripto continua funcionando normalmente.
"""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
import yfinance as yf

from rastreador.config import buscar

log = logging.getLogger(__name__)

# Quantos dias de historico buscar para cada tamanho de candle
PERIODO_POR_TIMEFRAME = {"1d": "2y", "1h": "3mo", "1wk": "5y"}


def buscar_historico(
    ticker: str,
    timeframe: str = "1d",
    limite: int = 200,
) -> pd.DataFrame:
    """Historico de um papel ou indice, com as colunas no mesmo padrao do cripto."""
    periodo = PERIODO_POR_TIMEFRAME.get(timeframe, "2y")
    bruto = yf.Ticker(ticker).history(period=periodo, interval=timeframe)
    if bruto.empty:
        raise ValueError(f"Yahoo Finance nao devolveu dados para {ticker}")

    tabela = bruto.rename(
        columns={
            "Open": "abertura",
            "High": "maxima",
            "Low": "minima",
            "Close": "fechamento",
            "Volume": "volume",
        }
    )[["abertura", "maxima", "minima", "fechamento", "volume"]]
    tabela.index.name = "data"
    return tabela.tail(limite)


def _coletar_grupo(config: dict[str, Any], grupo: str) -> dict[str, pd.DataFrame]:
    if not buscar(config, f"ativos.{grupo}.ativo", False):
        log.info("Coleta de %s desligada no config.", grupo)
        return {}

    tickers: list[str] = list(buscar(config, f"ativos.{grupo}.lista", []) or [])
    timeframe = buscar(config, f"ativos.{grupo}.timeframe", "1d")
    limite = int(buscar(config, f"ativos.{grupo}.candles", 200))

    historico: dict[str, pd.DataFrame] = {}
    for ticker in tickers:
        try:
            historico[ticker] = buscar_historico(ticker, timeframe, limite)
        except Exception as erro:
            log.warning("Falha ao buscar %s: %s", ticker, erro)
    if tickers:
        log.info("%s: %d de %d tickers coletados", grupo, len(historico), len(tickers))
    return historico


def coletar(config: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Junta acoes da B3 e indices num unico dicionario."""
    return {**_coletar_grupo(config, "acoes_br"), **_coletar_grupo(config, "indices")}
