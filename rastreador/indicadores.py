"""Calculo dos indicadores tecnicos sobre uma tabela de candles.

Todas as funcoes recebem o DataFrame vindo da coleta (colunas: abertura, maxima,
minima, fechamento, volume) e devolvem valores prontos para as regras de sinal.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

# Quantas horas cada candle representa, para converter janelas em periodos
HORAS_POR_CANDLE = {
    "1m": 1 / 60, "5m": 5 / 60, "15m": 0.25, "30m": 0.5,
    "1h": 1, "2h": 2, "4h": 4, "6h": 6, "12h": 12,
    "1d": 24, "1wk": 168,
}


@dataclass(frozen=True)
class Leitura:
    """Fotografia dos indicadores no ultimo candle disponivel."""

    preco: float
    rsi: float | None = None
    macd: float | None = None
    macd_sinal: float | None = None
    macd_histograma: float | None = None
    macd_histograma_anterior: float | None = None
    ema_curta: float | None = None
    ema_longa: float | None = None
    ema_curta_anterior: float | None = None
    ema_longa_anterior: float | None = None
    variacao_pct: float | None = None

    @property
    def macd_cruzou_para_cima(self) -> bool:
        if self.macd_histograma is None or self.macd_histograma_anterior is None:
            return False
        return self.macd_histograma_anterior <= 0 < self.macd_histograma

    @property
    def macd_cruzou_para_baixo(self) -> bool:
        if self.macd_histograma is None or self.macd_histograma_anterior is None:
            return False
        return self.macd_histograma_anterior >= 0 > self.macd_histograma

    @property
    def ema_cruzou_para_cima(self) -> bool:
        if None in (self.ema_curta, self.ema_longa,
                    self.ema_curta_anterior, self.ema_longa_anterior):
            return False
        return (self.ema_curta_anterior <= self.ema_longa_anterior
                and self.ema_curta > self.ema_longa)

    @property
    def ema_cruzou_para_baixo(self) -> bool:
        if None in (self.ema_curta, self.ema_longa,
                    self.ema_curta_anterior, self.ema_longa_anterior):
            return False
        return (self.ema_curta_anterior >= self.ema_longa_anterior
                and self.ema_curta < self.ema_longa)


def rsi(fechamento: pd.Series, periodo: int = 14) -> pd.Series:
    """Indice de forca relativa (Wilder). Abaixo de 30 = sobrevendido, acima de 70 = sobrecomprado."""
    diferenca = fechamento.diff()
    ganho = diferenca.clip(lower=0)
    perda = -diferenca.clip(upper=0)
    # Media exponencial de Wilder: alpha = 1/periodo
    media_ganho = ganho.ewm(alpha=1 / periodo, adjust=False, min_periods=periodo).mean()
    media_perda = perda.ewm(alpha=1 / periodo, adjust=False, min_periods=periodo).mean()
    forca = media_ganho / media_perda.replace(0, pd.NA)
    resultado = 100 - (100 / (1 + forca))
    # Perda zero em toda a janela significa alta continua: RSI 100
    return resultado.fillna(100).where(media_perda.notna(), other=pd.NA)


def ema(fechamento: pd.Series, periodo: int) -> pd.Series:
    """Media movel exponencial."""
    return fechamento.ewm(span=periodo, adjust=False, min_periods=periodo).mean()


def macd(
    fechamento: pd.Series,
    rapida: int = 12,
    lenta: int = 26,
    sinal: int = 9,
) -> pd.DataFrame:
    """MACD classico. O histograma e a diferenca entre a linha MACD e a linha de sinal."""
    linha = ema(fechamento, rapida) - ema(fechamento, lenta)
    linha_sinal = linha.ewm(span=sinal, adjust=False, min_periods=sinal).mean()
    return pd.DataFrame(
        {"macd": linha, "sinal": linha_sinal, "histograma": linha - linha_sinal}
    )


def variacao_pct(fechamento: pd.Series, periodos: int = 1) -> float | None:
    """Variacao percentual entre o candle atual e o de N periodos atras."""
    if len(fechamento) <= periodos:
        return None
    antes = float(fechamento.iloc[-1 - periodos])
    agora = float(fechamento.iloc[-1])
    if antes == 0:
        return None
    return (agora / antes - 1) * 100


def periodos_para_janela(timeframe: str, janela_horas: float) -> int:
    """Converte uma janela em horas para numero de candles daquele timeframe."""
    horas = HORAS_POR_CANDLE.get(timeframe, 1)
    return max(1, round(janela_horas / horas))


def _ultimo(serie: pd.Series, posicao: int = -1) -> float | None:
    if len(serie) < abs(posicao):
        return None
    valor = serie.iloc[posicao]
    return None if pd.isna(valor) else float(valor)


def calcular(
    candles: pd.DataFrame,
    config_sinais: dict,
    timeframe: str = "1h",
) -> Leitura:
    """Roda todos os indicadores ligados no config e devolve a leitura do ultimo candle."""
    fechamento = candles["fechamento"].astype("float64")
    leitura: dict[str, float | None] = {"preco": float(fechamento.iloc[-1])}

    conf_rsi = config_sinais.get("rsi", {})
    if conf_rsi.get("ativo", True):
        leitura["rsi"] = _ultimo(rsi(fechamento, int(conf_rsi.get("periodo", 14))))

    conf_macd = config_sinais.get("macd", {})
    if conf_macd.get("ativo", True):
        tabela = macd(
            fechamento,
            int(conf_macd.get("media_rapida", 12)),
            int(conf_macd.get("media_lenta", 26)),
            int(conf_macd.get("linha_sinal", 9)),
        )
        leitura["macd"] = _ultimo(tabela["macd"])
        leitura["macd_sinal"] = _ultimo(tabela["sinal"])
        leitura["macd_histograma"] = _ultimo(tabela["histograma"])
        leitura["macd_histograma_anterior"] = _ultimo(tabela["histograma"], -2)

    conf_ema = config_sinais.get("ema", {})
    if conf_ema.get("ativo", True):
        curta = ema(fechamento, int(conf_ema.get("curta", 21)))
        longa = ema(fechamento, int(conf_ema.get("longa", 50)))
        leitura["ema_curta"] = _ultimo(curta)
        leitura["ema_longa"] = _ultimo(longa)
        leitura["ema_curta_anterior"] = _ultimo(curta, -2)
        leitura["ema_longa_anterior"] = _ultimo(longa, -2)

    conf_variacao = config_sinais.get("variacao", {})
    if conf_variacao.get("ativo", True):
        periodos = periodos_para_janela(
            timeframe, float(conf_variacao.get("janela_horas", 1))
        )
        leitura["variacao_pct"] = variacao_pct(fechamento, periodos)

    return Leitura(**leitura)
