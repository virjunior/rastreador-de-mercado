"""Backtest das regras de sinal sobre historico da Binance.

Simulacao offline sem gravar no banco de producao. Usa os mesmos
indicadores, regras e logica de cooldown do sistema ao vivo.
"""

from __future__ import annotations

import logging
from datetime import timedelta

import numpy as np
import pandas as pd

from rastreador import indicadores
from rastreador.config import buscar
from rastreador.historico.conferencia import julgar

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Coleta paginada de historico longo
# ---------------------------------------------------------------------------

def buscar_historico(
    exchange,
    simbolo: str,
    timeframe: str = "1h",
    dias: int = 730,
) -> pd.DataFrame:
    """Baixa N dias de candles paginando (Binance: max 1 000 por requisicao)."""
    ms_por_candle = int(indicadores.HORAS_POR_CANDLE.get(timeframe, 1) * 3_600_000)
    agora = exchange.milliseconds()
    since = agora - dias * 86_400_000

    todos: list = []
    while True:
        lote = exchange.fetch_ohlcv(simbolo, timeframe=timeframe, since=since, limit=1000)
        if not lote:
            break
        todos.extend(lote)
        if lote[-1][0] >= agora - ms_por_candle:
            break
        since = lote[-1][0] + ms_por_candle

    tabela = pd.DataFrame(
        todos, columns=["data", "abertura", "maxima", "minima", "fechamento", "volume"]
    )
    tabela["data"] = pd.to_datetime(tabela["data"], unit="ms", utc=True)
    tabela = tabela.set_index("data").sort_index()
    return tabela[~tabela.index.duplicated(keep="last")]


# ---------------------------------------------------------------------------
# Versoes vetorizadas das funcoes de nota (cada uma retorna pd.Series)
# ---------------------------------------------------------------------------

def _nota_rsi_serie(rsi_s: pd.Series, conf: dict) -> pd.Series:
    sv = float(conf.get("sobrevendido", 30))
    sc = float(conf.get("sobrecomprado", 70))
    v = rsi_s.values.astype(float)
    nota = np.where(
        np.isnan(v), np.nan,
        np.where(v <= sv, 1.0,
        np.where(v >= sc, -1.0,
        np.where(v < 50, (50 - v) / (50 - sv),
                         -(v - 50) / (sc - 50))))
    )
    return pd.Series(nota, index=rsi_s.index)


def _nota_macd_serie(hist: pd.Series) -> pd.Series:
    h = hist.values.astype(float)
    a = np.roll(h, 1); a[0] = np.nan  # candle anterior
    valida = ~np.isnan(h) & ~np.isnan(a)
    nota = np.where(
        ~valida, np.nan,
        np.where((a <= 0) & (h > 0), 1.0,     # cruzou para cima
        np.where((a >= 0) & (h < 0), -1.0,    # cruzou para baixo
        np.where(h > 0, 0.3, -0.3)))
    )
    return pd.Series(nota, index=hist.index)


def _nota_ema_serie(curta: pd.Series, longa: pd.Series) -> pd.Series:
    c = curta.values.astype(float)
    l = longa.values.astype(float)
    ca = np.roll(c, 1); ca[0] = np.nan
    la = np.roll(l, 1); la[0] = np.nan
    valida = ~np.isnan(c) & ~np.isnan(l) & ~np.isnan(ca) & ~np.isnan(la)
    nota = np.where(
        ~valida, np.nan,
        np.where((ca <= la) & (c > l), 1.0,    # golden cross
        np.where((ca >= la) & (c < l), -1.0,   # death cross
        np.where(c > l, 0.4, -0.4)))
    )
    return pd.Series(nota, index=curta.index)


def _nota_variacao_serie(fechamento: pd.Series, conf: dict, timeframe: str) -> pd.Series:
    janela = float(conf.get("janela_horas", 1))
    periodos = indicadores.periodos_para_janela(timeframe, janela)
    lim_alta = float(conf.get("pct_alta", 5.0))
    lim_baixa = float(conf.get("pct_baixa", -5.0))

    pct = (fechamento / fechamento.shift(periodos) - 1) * 100
    p = pct.values.astype(float)
    ref = np.where(p >= 0, lim_alta, abs(lim_baixa))
    # evita divisao por zero se os limites forem 0
    ref = np.where(ref == 0, 1.0, ref)
    nota = np.where(
        np.isnan(p), np.nan,
        np.where(p >= lim_alta, 1.0,
        np.where(p <= lim_baixa, -1.0,
                 (p / ref) * 0.5))
    )
    return pd.Series(nota, index=fechamento.index)


# ---------------------------------------------------------------------------
# Score vetorizado para toda a serie de candles
# ---------------------------------------------------------------------------

def serie_score(
    candles: pd.DataFrame,
    config_sinais: dict,
    timeframe: str = "1h",
) -> tuple[pd.Series, dict[str, pd.Series]]:
    """Calcula o score ponderado e as notas individuais para todos os candles.

    Retorna (score_serie, {"rsi": serie, "macd": serie, ...}).
    """
    fechamento = candles["fechamento"].astype("float64")
    pesos_dict: dict = config_sinais.get("pesos", {})

    # (nome, serie_de_notas, peso)
    pares: list[tuple[str, pd.Series, float]] = []

    conf_rsi = config_sinais.get("rsi", {})
    if conf_rsi.get("ativo", True):
        peso = float(pesos_dict.get("rsi", 0))
        if peso > 0:
            rsi_s = indicadores.rsi(fechamento, int(conf_rsi.get("periodo", 14)))
            pares.append(("rsi", _nota_rsi_serie(rsi_s, conf_rsi), peso))

    conf_macd = config_sinais.get("macd", {})
    if conf_macd.get("ativo", True):
        peso = float(pesos_dict.get("macd", 0))
        if peso > 0:
            tab = indicadores.macd(
                fechamento,
                int(conf_macd.get("media_rapida", 12)),
                int(conf_macd.get("media_lenta", 26)),
                int(conf_macd.get("linha_sinal", 9)),
            )
            pares.append(("macd", _nota_macd_serie(tab["histograma"]), peso))

    conf_ema = config_sinais.get("ema", {})
    if conf_ema.get("ativo", True):
        peso = float(pesos_dict.get("ema", 0))
        if peso > 0:
            c = indicadores.ema(fechamento, int(conf_ema.get("curta", 21)))
            lg = indicadores.ema(fechamento, int(conf_ema.get("longa", 50)))
            pares.append(("ema", _nota_ema_serie(c, lg), peso))

    conf_var = config_sinais.get("variacao", {})
    if conf_var.get("ativo", True):
        peso = float(pesos_dict.get("variacao", 0))
        if peso > 0:
            pares.append(("variacao", _nota_variacao_serie(fechamento, conf_var, timeframe), peso))

    # `inverter` do config vale aqui tambem. Estas series sao uma reimplementacao
    # vetorizada de regras.py: o que for acrescentado la precisa ser espelhado
    # aqui, senao o backtest mede regras diferentes das que rodam de verdade -
    # foi o que aconteceu em 09/08/2026, quando o MACD invertido nao chegou ao
    # backtest e os resultados mediram outra coisa.
    pares = [
        (nome, -serie if config_sinais.get(nome, {}).get("inverter", False) else serie, peso)
        for nome, serie, peso in pares
    ]

    notas_dict = {nome: serie for nome, serie, _ in pares}

    if not pares:
        return pd.Series(np.nan, index=candles.index), {}

    mat = np.column_stack([s.values for _, s, _ in pares]).astype(float)
    pesos = np.array([p for _, _, p in pares])
    validas = ~np.isnan(mat)
    soma_p = np.where(validas, pesos, 0.0).sum(axis=1)
    soma_n = np.where(validas, mat * pesos, 0.0).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        scores = np.where(soma_p > 0, soma_n / soma_p, np.nan)

    return pd.Series(scores, index=candles.index), notas_dict


# ---------------------------------------------------------------------------
# Deteccao de sinais com cooldown
# ---------------------------------------------------------------------------

def detectar_sinais(
    ativo: str,
    candles: pd.DataFrame,
    config: dict,
    timeframe: str = "1h",
    cooldown_horas: float = 6.0,
    aquecimento: int = 60,
) -> pd.DataFrame:
    """Simula os alertas que o sistema teria gerado, aplicando cooldown."""
    config_sinais = buscar(config, "sinais", {}) or {}
    limiar_alta = float(buscar(config, "sinais.limiar_alta", 0.20))
    limiar_baixa = float(buscar(config, "sinais.limiar_baixa", -0.20))

    scores, notas = serie_score(candles, config_sinais, timeframe)
    scores = scores.iloc[aquecimento:]

    cooldown = timedelta(hours=cooldown_horas)
    ultimo: dict[str, object] = {"ALTA": None, "BAIXA": None}
    linhas = []

    for ts, score in scores.items():
        if np.isnan(score):
            continue
        if score >= limiar_alta:
            direcao = "ALTA"
        elif score <= limiar_baixa:
            direcao = "BAIXA"
        else:
            continue

        ult = ultimo[direcao]
        if ult is not None and (ts - ult) < cooldown:  # type: ignore[operator]
            continue
        ultimo[direcao] = ts

        preco = float(candles.loc[ts, "fechamento"])
        forca = ("forte" if abs(score) >= 0.60
                 else "moderado" if abs(score) >= 0.35
                 else "fraco")

        linha: dict = {
            "momento": ts,
            "ativo": ativo,
            "direcao": direcao,
            "score": round(float(score), 3),
            "forca": forca,
            "preco": preco,
        }
        for nome, serie in notas.items():
            val = serie.loc[ts] if ts in serie.index else np.nan
            linha[f"nota_{nome}"] = round(float(val), 3) if not np.isnan(val) else None
        linhas.append(linha)

    colunas = ["momento", "ativo", "direcao", "score", "forca", "preco",
               "nota_rsi", "nota_macd", "nota_ema", "nota_variacao"]
    if not linhas:
        return pd.DataFrame(columns=colunas)
    df = pd.DataFrame(linhas)
    for col in colunas:
        if col not in df.columns:
            df[col] = None
    return df[colunas]


# ---------------------------------------------------------------------------
# Conferencia: preco futuro ja esta no historico
# ---------------------------------------------------------------------------

def conferir(
    alertas: pd.DataFrame,
    candles: pd.DataFrame,
    janelas: list[int] | None = None,
    faixa_neutra_pct: float | dict[int, float] = 1.0,
) -> pd.DataFrame:
    """Para cada alerta, busca o preco nas janelas futuras e julga o resultado.

    A faixa neutra pode ser um numero so ou um valor por janela: o preco anda
    muito mais em sete dias do que em uma hora, e usar o mesmo corte nas duas
    joga quase tudo de 1h na vala do "neutro".
    """
    if alertas.empty:
        return pd.DataFrame()

    janelas = janelas or [1, 24, 168]
    fechamento = candles["fechamento"].astype("float64")
    idx = fechamento.index

    linhas = []
    for _, alerta in alertas.iterrows():
        ts = alerta["momento"]
        preco_entrada = float(alerta["preco"])

        for horas in janelas:
            ts_alvo = ts + pd.Timedelta(hours=horas)
            pos = idx.searchsorted(ts_alvo)
            if pos >= len(idx):
                continue  # historico nao cobre essa janela

            preco_saida = float(fechamento.iloc[pos])
            variacao = (preco_saida / preco_entrada - 1) * 100
            faixa = (faixa_neutra_pct.get(horas, 1.0)
                     if isinstance(faixa_neutra_pct, dict) else faixa_neutra_pct)
            veredito = julgar(str(alerta["direcao"]), variacao, faixa)

            linha = alerta.to_dict()
            linha.update({
                "horas": horas,
                "preco_saida": preco_saida,
                "variacao_pct": round(variacao, 4),
                "veredito": veredito,
            })
            linhas.append(linha)

    return pd.DataFrame(linhas) if linhas else pd.DataFrame()


# ---------------------------------------------------------------------------
# Relatorio de placar
# ---------------------------------------------------------------------------

def _placar(sub: pd.DataFrame) -> tuple[int, int, int, float]:
    a = int((sub["veredito"] == "acerto").sum())
    e = int((sub["veredito"] == "erro").sum())
    n = int((sub["veredito"] == "neutro").sum())
    taxa = a / (a + e) * 100 if (a + e) > 0 else 0.0
    return a, e, n, taxa


def relatorio(resultados: pd.DataFrame) -> str:
    if resultados.empty:
        return "Sem resultados para reportar."

    linhas: list[str] = []

    for horas in sorted(resultados["horas"].unique()):
        sub = resultados[resultados["horas"] == horas]
        label = f"+{horas}h" if int(horas) < 168 else "+7d"
        a, e, n, taxa = _placar(sub)
        total = len(sub)
        linhas += [
            "",
            f"{'='*52}",
            f"  Janela {label}  —  {total} sinais",
            f"{'='*52}",
            f"  Acertos : {a:4d}  ({a / total * 100:5.1f}%)",
            f"  Erros   : {e:4d}  ({e / total * 100:5.1f}%)",
            f"  Neutros : {n:4d}  ({n / total * 100:5.1f}%)",
            f"  Taxa (sem neutros): {taxa:.1f}%",
        ]

        linhas.append("\n  Por direcao:")
        for direcao in ["ALTA", "BAIXA"]:
            d = sub[sub["direcao"] == direcao]
            if d.empty:
                continue
            a2, e2, _, taxa2 = _placar(d)
            linhas.append(f"    {direcao:5s}  {len(d):4d} sinais  ->  {taxa2:.0f}% acertos")

        linhas.append("\n  Por forca:")
        for forca in ["forte", "moderado", "fraco"]:
            f_sub = sub[sub["forca"] == forca]
            if f_sub.empty:
                continue
            a3, _, _, taxa3 = _placar(f_sub)
            linhas.append(f"    {forca:8s}  {len(f_sub):4d} sinais  ->  {taxa3:.0f}% acertos")

        linhas.append("\n  Por ativo:")
        for ativo in sorted(sub["ativo"].unique()):
            at = sub[sub["ativo"] == ativo]
            a4, _, _, taxa4 = _placar(at)
            linhas.append(f"    {ativo:14s}  {len(at):4d} sinais  ->  {taxa4:.0f}% acertos")

    return "\n".join(linhas)
