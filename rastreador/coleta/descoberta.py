"""Descoberta de moedas novas com potencial - e com nota de risco.

AVISO IMPORTANTE
----------------
Moeda nova e pequena e o terreno preferido de golpe, esquema de bombear e largar
(pump and dump) e rug pull. A nota de risco calculada aqui usa apenas dados
publicos de mercado (liquidez, idade, tamanho, distribuicao e volatilidade).
Ela REDUZ a chance de cair em cilada obvia, mas NAO detecta contrato malicioso,
carteira concentrada nem equipe anonima. Nota baixa nao significa investimento
seguro.

Fonte: CoinGecko (gratis, sem chave obrigatoria). Como o programa roda a cada 15
minutos e a API gratuita tem limite de chamadas, os dados de cada moeda ficam em
cache local por 24 horas.
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from rastreador.config import RAIZ, buscar

log = logging.getLogger(__name__)

BASE = "https://api.coingecko.com/api/v3"
TEMPO_LIMITE = 20
# A API gratuita do CoinGecko aceita poucas chamadas por minuto e responde 429
# quando passa disso. O intervalo abaixo e respeitado entre TODAS as chamadas.
INTERVALO_MINIMO = 10.0
ESPERA_APOS_429 = 20.0
TENTATIVAS = 3
CACHE = RAIZ / "dados" / "cache_coingecko.json"
VALIDADE_CACHE_HORAS = 24

_ultima_chamada = 0.0

# Referencias usadas para transformar cada fator em nota de risco de 0 a 1.
# Atingido o valor de referencia, o fator deixa de contribuir para o risco.
LIQUIDEZ_CONFORTAVEL = 0.10      # volume de 24h equivalente a 10% do market cap
IDADE_CONFORTAVEL_DIAS = 365
# Teto do historico gratuito do CoinGecko. Idade igual ou maior que isso nao
# significa "um ano de vida": significa "nao da para saber, e mais de um ano".
HISTORICO_MAXIMO_DIAS = 364
MARKET_CAP_CONFORTAVEL = 500_000_000
EXCHANGES_CONFORTAVEIS = 20
# Ancoras da escala de volatilidade, em variacao de 7 dias:
VOLATILIDADE_IRRELEVANTE_PCT = 10.0    # abaixo disso nao conta como risco
VOLATILIDADE_MEIA_NOTA_PCT = 100.0     # dobrar de preco na semana vale meia nota
VOLATILIDADE_NOTA_CHEIA_PCT = 1000.0   # multiplicar por 11 vale a nota inteira
# Acima disso a moeda entra como "risco alto" doa a quem doer: quem compra
# depois de uma subida dessas esta comprando o topo. O gatilho e baixo de
# proposito - os cinco casos reais de 09/08 subiram de 202% a 1075% em sete
# dias, e quatro deles sairiam como "risco baixo" sem este piso.
VARIACAO_QUE_FORCA_RISCO_ALTO = 150.0
PISO_DE_RISCO = 60


@dataclass(frozen=True)
class MoedaNova:
    id: str
    simbolo: str
    nome: str
    preco: float
    market_cap: float
    volume_24h: float
    variacao_24h: float
    variacao_7d: float
    dias_de_vida: int | None
    exchanges: int | None
    nota_risco: int
    fatores_risco: list[str] = field(default_factory=list)

    @property
    def classificacao_risco(self) -> str:
        if self.nota_risco < 30:
            return "risco baixo"
        if self.nota_risco < 50:
            return "risco medio"
        if self.nota_risco < 70:
            return "risco alto"
        return "risco muito alto"

    @property
    def url(self) -> str:
        return f"https://www.coingecko.com/en/coins/{self.id}"

    def resumo(self) -> str:
        idade = (
            "1 ano+" if (self.dias_de_vida or 0) >= HISTORICO_MAXIMO_DIAS
            else f"{self.dias_de_vida}d" if self.dias_de_vida is not None
            else "idade ?"
        )
        return (f"{self.simbolo.upper():<10} {self.variacao_7d:+7.1f}% em 7d  "
                f"cap {self.market_cap/1e6:>8,.1f}M  {idade:>6}  "
                f"risco {self.nota_risco:>3}/100 ({self.classificacao_risco})")


# ----------------------------------------------------------------------------
# Chamadas a API
# ----------------------------------------------------------------------------

def _cabecalhos(chave: str | None) -> dict[str, str]:
    return {"x-cg-demo-api-key": chave} if chave else {}


def _esperar_a_vez() -> None:
    """Segura a chamada para nao estourar o limite da API gratuita."""
    global _ultima_chamada
    espera = INTERVALO_MINIMO - (time.monotonic() - _ultima_chamada)
    if espera > 0:
        time.sleep(espera)
    _ultima_chamada = time.monotonic()


def _pegar(caminho: str, parametros: dict[str, Any], chave: str | None) -> Any:
    """Chamada a API com respeito ao limite e nova tentativa em caso de 429."""
    for tentativa in range(1, TENTATIVAS + 1):
        _esperar_a_vez()
        resposta = requests.get(
            f"{BASE}{caminho}",
            params=parametros,
            headers=_cabecalhos(chave),
            timeout=TEMPO_LIMITE,
        )
        if resposta.status_code == 429:
            if tentativa == TENTATIVAS:
                resposta.raise_for_status()
            espera = float(resposta.headers.get("Retry-After") or ESPERA_APOS_429)
            log.info("CoinGecko pediu calma (429). Esperando %.0fs...", espera)
            time.sleep(espera)
            continue
        resposta.raise_for_status()
        return resposta.json()
    raise RuntimeError("CoinGecko recusou a chamada apos varias tentativas")


def listar_mercado(chave: str | None = None, quantidade: int = 250) -> list[dict]:
    """Moedas ordenadas por volume, com variacao de 24h e 7d."""
    return _pegar(
        "/coins/markets",
        {
            "vs_currency": "usd",
            "order": "volume_desc",
            "per_page": min(quantidade, 250),
            "page": 1,
            "price_change_percentage": "24h,7d",
            "sparkline": "false",
        },
        chave,
    )


# ----------------------------------------------------------------------------
# Cache dos dados que raramente mudam (idade e numero de exchanges)
# ----------------------------------------------------------------------------

def _ler_cache() -> dict[str, dict]:
    if not CACHE.exists():
        return {}
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as erro:
        log.warning("Cache do CoinGecko ilegivel, recomecando: %s", erro)
        return {}


def _gravar_cache(cache: dict[str, dict]) -> None:
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2), encoding="utf-8")


def _cache_valido(registro: dict) -> bool:
    quando = registro.get("quando")
    if not quando:
        return False
    idade = datetime.now(timezone.utc) - datetime.fromisoformat(quando)
    return idade < timedelta(hours=VALIDADE_CACHE_HORAS)


def detalhar(moeda_id: str, chave: str | None, cache: dict[str, dict]) -> dict:
    """Idade e numero de exchanges da moeda, usando cache de 24h."""
    registro = cache.get(moeda_id)
    if registro and _cache_valido(registro):
        return registro

    dados = _pegar(
        f"/coins/{moeda_id}",
        {
            "localization": "false",
            "tickers": "true",
            "market_data": "false",
            "community_data": "false",
            "developer_data": "false",
            "sparkline": "false",
        },
        chave,
    )

    tickers = dados.get("tickers") or []
    exchanges = len({t.get("market", {}).get("name") for t in tickers if t.get("market")})

    dias: int | None = None
    genesis = dados.get("genesis_date")
    if genesis:
        nascimento = datetime.fromisoformat(genesis).replace(tzinfo=timezone.utc)
        dias = (datetime.now(timezone.utc) - nascimento).days

    registro = {
        "dias": dias,
        "exchanges": exchanges,
        "quando": datetime.now(timezone.utc).isoformat(),
    }
    cache[moeda_id] = registro
    return registro


def _idade_por_historico(moeda_id: str, chave: str | None) -> int | None:
    """Quando nao ha data de criacao, usa o inicio do historico de precos.

    A conta gratuita do CoinGecko so entrega os ultimos 365 dias ("days=max" e
    pago). Isso basta: se o historico comeca ha 365 dias, a moeda ja tem pelo
    menos um ano - que e exatamente o ponto em que a idade deixa de contar como
    risco. Se comeca depois, a data inicial e a estreia da moeda no mercado.
    """
    try:
        dados = _pegar(
            f"/coins/{moeda_id}/market_chart",
            {"vs_currency": "usd", "days": "365"},
            chave,
        )
    except Exception as erro:
        log.warning("Sem historico de precos para %s: %s", moeda_id, erro)
        return None

    precos = dados.get("prices") or []
    if not precos:
        return None
    primeiro = datetime.fromtimestamp(precos[0][0] / 1000, tz=timezone.utc)
    return (datetime.now(timezone.utc) - primeiro).days


# ----------------------------------------------------------------------------
# Nota de risco
# ----------------------------------------------------------------------------

def calcular_risco(
    market_cap: float,
    volume_24h: float,
    dias: int | None,
    exchanges: int | None,
    variacao_7d: float,
    pesos: dict[str, Any],
) -> tuple[int, list[str]]:
    """Nota de 0 (mais seguro) a 100 (muito arriscado), com os motivos que pesaram.

    Cada fator vira uma fracao de 0 a 1 e e multiplicado pelo seu peso no config.
    Fator sem dado disponivel conta como risco cheio: informacao ausente e risco.
    """
    fatores: list[str] = []
    total = 0.0

    # 1. Liquidez: volume de 24h em relacao ao tamanho da moeda.
    #    Pouco volume significa dificuldade de vender sem derrubar o preco.
    peso = float(pesos.get("peso_liquidez", 30))
    proporcao = (volume_24h / market_cap) if market_cap else 0.0
    risco = 1 - min(proporcao / LIQUIDEZ_CONFORTAVEL, 1.0)
    total += peso * risco
    if risco > 0.5:
        fatores.append(f"liquidez baixa (volume de 24h e {proporcao*100:.1f}% do market cap)")

    # 2. Idade: quanto mais nova, menos historico para julgar.
    peso = float(pesos.get("peso_idade", 20))
    if dias is None:
        total += peso
        fatores.append("idade desconhecida")
    else:
        risco = 1 - min(dias / IDADE_CONFORTAVEL_DIAS, 1.0)
        total += peso * risco
        if risco > 0.5:
            fatores.append(f"moeda recente ({dias} dias de mercado)")

    # 3. Tamanho: quanto menor o market cap, mais facil de manipular o preco.
    peso = float(pesos.get("peso_market_cap", 20))
    risco = 1 - min(market_cap / MARKET_CAP_CONFORTAVEL, 1.0)
    total += peso * risco
    if risco > 0.7:
        fatores.append(f"market cap pequeno (US$ {market_cap/1e6:.1f}M)")

    # 4. Distribuicao: listada em poucos lugares significa saida estreita.
    peso = float(pesos.get("peso_distribuicao", 15))
    if exchanges is None:
        total += peso
        fatores.append("numero de exchanges desconhecido")
    else:
        risco = 1 - min(exchanges / EXCHANGES_CONFORTAVEIS, 1.0)
        total += peso * risco
        if risco > 0.5:
            fatores.append(f"listada em poucas exchanges ({exchanges})")

    # 5. Volatilidade: oscilacao violenta corta para os dois lados.
    #    Escala logaritmica: na conta antiga +100% e +1000% davam a mesma nota,
    #    entao uma moeda que multiplicou por 11 em uma semana saia com risco
    #    igual ao de uma que subiu o dobro. Agora +100% da metade da nota,
    #    +1000% da a nota cheia.
    peso = float(pesos.get("peso_volatilidade", 15))
    risco = _risco_volatilidade(variacao_7d)
    total += peso * risco
    if risco > 0.5:
        fatores.append(f"oscilacao violenta ({variacao_7d:+.0f}% em 7 dias)")

    # Piso: subiu demais em uma semana e arriscado por si so, mesmo que a moeda
    # seja grande, antiga e liquida. Sem isso, o TUT saia com 27/100 ("risco
    # baixo") depois de subir 1075% em sete dias - a etiqueta desmentia o aviso.
    if abs(variacao_7d) >= VARIACAO_QUE_FORCA_RISCO_ALTO:
        if total < PISO_DE_RISCO:
            fatores.append(
                f"preco disparou ({variacao_7d:+.0f}% em 7 dias): entrar agora e comprar o topo"
            )
        total = max(total, PISO_DE_RISCO)

    return round(min(total, 100)), fatores


def _risco_volatilidade(variacao_7d: float) -> float:
    """Fracao de 0 a 1, interpolada entre as ancoras em escala logaritmica.

    A conta antiga era linear com teto em 100%, entao +100% e +1075% davam a
    mesma nota cheia. Aqui +100% vale meia nota e a nota cheia so vem em
    +1000%, mas o intervalo entre eles continua crescendo - que e o ponto.
    """
    variacao = abs(variacao_7d)
    if variacao <= VOLATILIDADE_IRRELEVANTE_PCT:
        return 0.0

    piso = math.log10(VOLATILIDADE_IRRELEVANTE_PCT)
    teto = math.log10(VOLATILIDADE_NOTA_CHEIA_PCT)
    return min((math.log10(variacao) - piso) / (teto - piso), 1.0)


# ----------------------------------------------------------------------------
# Fluxo principal
# ----------------------------------------------------------------------------

def _passa_nos_filtros(moeda: dict, filtros: dict) -> bool:
    market_cap = moeda.get("market_cap") or 0
    volume = moeda.get("total_volume") or 0
    variacao_7d = moeda.get("price_change_percentage_7d_in_currency")

    if variacao_7d is None:
        return False
    if not (float(filtros.get("market_cap_min_usd", 0))
            <= market_cap
            <= float(filtros.get("market_cap_max_usd", float("inf")))):
        return False
    if volume < float(filtros.get("volume_24h_min_usd", 0)):
        return False
    if variacao_7d < float(filtros.get("variacao_7d_min_pct", 0)):
        return False
    return True


def coletar(config: dict, chave_api: str | None = None) -> list[MoedaNova]:
    """Procura moedas novas em movimento e devolve as que passam na nota de risco."""
    if not buscar(config, "descoberta.ativo", False):
        log.info("Descoberta de moedas novas desligada no config.")
        return []

    filtros = buscar(config, "descoberta.filtros", {}) or {}
    pesos = buscar(config, "descoberta.risco", {}) or {}
    nota_maxima = float(pesos.get("nota_maxima_para_alertar", 70))
    idade_minima = int(filtros.get("idade_minima_dias", 0))
    exchanges_minimas = int(filtros.get("exchanges_minimas", 0))
    maximo = int(buscar(config, "descoberta.max_por_rodada", 5))

    try:
        mercado = listar_mercado(chave_api)
    except Exception as erro:
        log.warning("Falha ao consultar o CoinGecko: %s", erro)
        return []

    candidatas = [m for m in mercado if _passa_nos_filtros(m, filtros)]
    log.info("Descoberta: %d moedas passaram nos filtros de mercado", len(candidatas))
    if not candidatas:
        return []

    # Os detalhes custam uma chamada por moeda, entao so as mais promissoras
    candidatas.sort(
        key=lambda m: m.get("price_change_percentage_7d_in_currency") or 0, reverse=True
    )
    candidatas = candidatas[: maximo * 2]

    cache = _ler_cache()
    achados: list[MoedaNova] = []

    for moeda in candidatas:
        moeda_id = moeda["id"]
        try:
            detalhes = detalhar(moeda_id, chave_api, cache)
        except Exception as erro:
            log.warning("Sem detalhes de %s: %s", moeda_id, erro)
            continue

        # A maioria das moedas nao tem data de criacao cadastrada. Nesse caso o
        # inicio do historico de precos serve de proxy para a idade de mercado.
        dias = detalhes.get("dias")
        if dias is None and not detalhes.get("idade_conferida"):
            dias = _idade_por_historico(moeda_id, chave_api)
            detalhes["dias"] = dias
            detalhes["idade_conferida"] = True
            cache[moeda_id] = detalhes

        exchanges = detalhes.get("exchanges")
        if dias is not None and dias < idade_minima:
            log.debug("%s descartada: %d dias de vida", moeda_id, dias)
            continue
        if exchanges is not None and exchanges < exchanges_minimas:
            log.debug("%s descartada: listada em %d exchanges", moeda_id, exchanges)
            continue

        nota, fatores = calcular_risco(
            market_cap=float(moeda.get("market_cap") or 0),
            volume_24h=float(moeda.get("total_volume") or 0),
            dias=dias,
            exchanges=exchanges,
            variacao_7d=float(moeda.get("price_change_percentage_7d_in_currency") or 0),
            pesos=pesos,
        )
        if nota > nota_maxima:
            log.debug("%s descartada: nota de risco %d", moeda_id, nota)
            continue

        achados.append(
            MoedaNova(
                id=moeda_id,
                simbolo=moeda.get("symbol", ""),
                nome=moeda.get("name", ""),
                preco=float(moeda.get("current_price") or 0),
                market_cap=float(moeda.get("market_cap") or 0),
                volume_24h=float(moeda.get("total_volume") or 0),
                variacao_24h=float(moeda.get("price_change_percentage_24h") or 0),
                variacao_7d=float(moeda.get("price_change_percentage_7d_in_currency") or 0),
                dias_de_vida=dias,
                exchanges=exchanges,
                nota_risco=nota,
                fatores_risco=fatores,
            )
        )
        if len(achados) >= maximo:
            break

    _gravar_cache(cache)
    achados.sort(key=lambda m: m.nota_risco)
    log.info("Descoberta: %d moedas aprovadas (risco ate %d)", len(achados), int(nota_maxima))
    return achados
