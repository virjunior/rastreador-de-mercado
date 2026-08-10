"""Transforma os indicadores em um sinal de ALTA, BAIXA ou NEUTRO.

Cada regra devolve uma nota de -1 (baixa) a +1 (alta). A nota final e a media
dessas notas ponderada pelos pesos do config.yaml. Os pesos e os limiares estao
todos no config justamente para poderem ser ajustados depois, com base no
placar semanal da etapa 7, sem mexer em codigo.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from rastreador.config import buscar
from rastreador.indicadores import Leitura, calcular

log = logging.getLogger(__name__)

ALTA = "ALTA"
BAIXA = "BAIXA"
NEUTRO = "NEUTRO"


@dataclass(frozen=True)
class Componente:
    """A contribuicao de uma regra para o sinal final."""

    nome: str
    nota: float
    peso: float
    descricao: str


@dataclass(frozen=True)
class Sinal:
    ativo: str
    direcao: str
    score: float
    preco: float
    leitura: Leitura
    componentes: list[Componente] = field(default_factory=list)
    momento: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def alerta(self) -> bool:
        return self.direcao != NEUTRO

    @property
    def forca(self) -> str:
        absoluto = abs(self.score)
        if absoluto >= 0.60:
            return "forte"
        if absoluto >= 0.35:
            return "moderado"
        return "fraco"

    @property
    def motivos(self) -> list[str]:
        """Descricao das regras que apontaram na mesma direcao do sinal."""
        if self.direcao == NEUTRO:
            return [c.descricao for c in self.componentes]
        sentido = 1 if self.direcao == ALTA else -1
        return [c.descricao for c in self.componentes if c.nota * sentido > 0]

    def resumo(self) -> str:
        return (f"{self.ativo}: {self.direcao} {self.forca} "
                f"(score {self.score:+.2f}) a {self.preco:,.4f}")


def _nota_rsi(leitura: Leitura, conf: dict) -> tuple[float, str] | None:
    if leitura.rsi is None:
        return None
    sobrevendido = float(conf.get("sobrevendido", 30))
    sobrecomprado = float(conf.get("sobrecomprado", 70))
    valor = leitura.rsi

    # .3g em vez de .0f: RSI 69,6 exibido como "70" ao lado de "acima de 70"
    # parecia contradicao. Assim o numero mostrado e o numero comparado.
    lido = f"RSI {valor:.3g}"

    if valor <= sobrevendido:
        return 1.0, f"{lido} - sobrevendido (abaixo de {sobrevendido:.0f})"
    if valor >= sobrecomprado:
        return -1.0, f"{lido} - sobrecomprado (acima de {sobrecomprado:.0f})"

    # Entre os extremos a nota cai proporcionalmente ate zero em RSI 50
    if valor < 50:
        nota = (50 - valor) / (50 - sobrevendido)
    else:
        nota = -(valor - 50) / (sobrecomprado - 50)

    return round(nota, 3), f"{lido} - {_tendencia_rsi(valor, sobrevendido, sobrecomprado)}"


def _tendencia_rsi(valor: float, sobrevendido: float, sobrecomprado: float) -> str:
    """Descreve onde o RSI esta, sem exagerar.

    A metade de cima da faixa neutra e mesmo neutra: dizer que um RSI 54 esta
    "caminhando para a zona cara" e inventar movimento que nao existe.
    """
    meio_caminho_cima = 50 + (sobrecomprado - 50) / 2       # 60, com o padrao 70
    meio_caminho_baixo = 50 - (50 - sobrevendido) / 2       # 40, com o padrao 30

    if meio_caminho_baixo <= valor <= meio_caminho_cima:
        return "neutro, sem inclinacao para nenhum lado"

    if valor > meio_caminho_cima:
        if valor >= sobrecomprado - 2:
            return f"quase na zona cara (acima de {sobrecomprado:.0f})"
        return "inclinado para o lado caro"

    if valor <= sobrevendido + 2:
        return f"quase na zona barata (abaixo de {sobrevendido:.0f})"
    return "inclinado para o lado barato"


def _nota_macd(leitura: Leitura, conf: dict) -> tuple[float, str] | None:
    if leitura.macd_histograma is None:
        return None
    if leitura.macd_cruzou_para_cima:
        return 1.0, "MACD cruzou para cima - virada de tendencia de alta"
    if leitura.macd_cruzou_para_baixo:
        return -1.0, "MACD cruzou para baixo - virada de tendencia de baixa"
    # Sem cruzamento, o histograma so confirma fracamente a tendencia atual
    if leitura.macd_histograma > 0:
        return 0.3, "MACD acima da linha de sinal - tendencia de alta em curso"
    return -0.3, "MACD abaixo da linha de sinal - tendencia de baixa em curso"


def _nota_ema(leitura: Leitura, conf: dict) -> tuple[float, str] | None:
    if leitura.ema_curta is None or leitura.ema_longa is None:
        return None
    curta = int(conf.get("curta", 21))
    longa = int(conf.get("longa", 50))
    if leitura.ema_cruzou_para_cima:
        return 1.0, f"EMA {curta} cruzou acima da EMA {longa} - golden cross"
    if leitura.ema_cruzou_para_baixo:
        return -1.0, f"EMA {curta} cruzou abaixo da EMA {longa} - death cross"
    if leitura.ema_curta > leitura.ema_longa:
        return 0.4, f"EMA {curta} acima da EMA {longa} - tendencia de alta"
    return -0.4, f"EMA {curta} abaixo da EMA {longa} - tendencia de baixa"


def _nota_variacao(leitura: Leitura, conf: dict) -> tuple[float, str] | None:
    if leitura.variacao_pct is None:
        return None
    pct = leitura.variacao_pct
    janela = float(conf.get("janela_horas", 1))
    limite_alta = float(conf.get("pct_alta", 5.0))
    limite_baixa = float(conf.get("pct_baixa", -5.0))

    if pct >= limite_alta:
        return 1.0, f"Subiu {pct:+.1f}% em {janela:g}h - movimento brusco de alta"
    if pct <= limite_baixa:
        return -1.0, f"Caiu {pct:+.1f}% em {janela:g}h - movimento brusco de baixa"

    referencia = limite_alta if pct >= 0 else abs(limite_baixa)
    nota = (pct / referencia) * 0.5 if referencia else 0.0
    return round(nota, 3), f"Variou {pct:+.1f}% em {janela:g}h - sem movimento brusco"


REGRAS = {
    "rsi": _nota_rsi,
    "macd": _nota_macd,
    "ema": _nota_ema,
    "variacao": _nota_variacao,
}


def avaliar(
    ativo: str,
    candles: pd.DataFrame,
    config: dict,
    timeframe: str = "1h",
) -> Sinal | None:
    """Calcula os indicadores do ativo e devolve o sinal resultante."""
    config_sinais = buscar(config, "sinais", {}) or {}
    if len(candles) < 60:
        log.debug("%s: historico curto demais (%d candles)", ativo, len(candles))
        return None

    leitura = calcular(candles, config_sinais, timeframe)
    pesos = buscar(config, "sinais.pesos", {}) or {}

    componentes: list[Componente] = []
    for nome, funcao in REGRAS.items():
        conf_regra = config_sinais.get(nome, {})
        if not conf_regra.get("ativo", True):
            continue
        peso = float(pesos.get(nome, 0))
        if peso <= 0:
            continue
        resultado = funcao(leitura, conf_regra)
        if resultado is None:  # indicador sem dado suficiente
            continue
        nota, descricao = resultado

        # Indicador que erra de forma consistente vale como sinal ao contrario.
        # O backtest de 2 anos mostrou isso no MACD: com nota forte ele acertou
        # 46,9% e 46,4% nas duas metades do periodo - errado, mas sempre errado.
        if conf_regra.get("inverter", False):
            nota = -nota
            descricao = f"{descricao} [lido ao contrario]"

        componentes.append(Componente(nome, nota, peso, descricao))

    if not componentes:
        return None

    peso_total = sum(c.peso for c in componentes)
    score = sum(c.nota * c.peso for c in componentes) / peso_total

    limiar_alta = float(buscar(config, "sinais.limiar_alta", 0.20))
    limiar_baixa = float(buscar(config, "sinais.limiar_baixa", -0.20))
    if score >= limiar_alta:
        direcao = ALTA
    elif score <= limiar_baixa:
        direcao = BAIXA
    else:
        direcao = NEUTRO

    return Sinal(
        ativo=ativo,
        direcao=direcao,
        score=round(score, 3),
        preco=leitura.preco,
        leitura=leitura,
        componentes=componentes,
    )


def avaliar_todos(
    historico: dict[str, pd.DataFrame],
    config: dict,
    timeframe: str = "1h",
) -> list[Sinal]:
    """Avalia varios ativos e devolve os sinais ordenados do mais forte para o mais fraco."""
    sinais: list[Sinal] = []
    for ativo, candles in historico.items():
        try:
            sinal = avaliar(ativo, candles, config, timeframe)
        except Exception as erro:
            log.warning("Falha ao avaliar %s: %s", ativo, erro)
            continue
        if sinal:
            sinais.append(sinal)
    return sorted(sinais, key=lambda s: abs(s.score), reverse=True)


def filtrar_por_sentimento(sinais: list[Sinal], indice, config: dict) -> list[Sinal]:
    """Opcional: usa o medo e ganancia como freio (liga em sentimento.usar_como_filtro).

    Em ganancia extrema, sinal de compra costuma chegar no topo; em medo extremo,
    sinal de venda costuma chegar no fundo. Com o filtro ligado, esses sao descartados.
    """
    if indice is None or not buscar(config, "sentimento.medo_ganancia.usar_como_filtro", False):
        return sinais

    abaixo = int(buscar(config, "sentimento.medo_ganancia.alerta_abaixo_de", 20))
    acima = int(buscar(config, "sentimento.medo_ganancia.alerta_acima_de", 80))
    extremo = indice.em_extremo(abaixo, acima)
    if extremo is None:
        return sinais

    descartar = ALTA if extremo == "ganancia" else BAIXA
    filtrados = [s for s in sinais if s.direcao != descartar]
    if len(filtrados) != len(sinais):
        log.info(
            "Filtro de sentimento (%s extremo, indice %d): %d sinais de %s descartados",
            extremo, indice.valor, len(sinais) - len(filtrados), descartar,
        )
    return filtrados
