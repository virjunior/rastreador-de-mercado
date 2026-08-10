"""Preco de agora, para a carteira de papel.

**A unica parte do professor que fala com a internet fora o Telegram.** O quiz
usa o preco gravado no alerta e a devolutiva le o que a conferencia gravou -
nenhum dos dois precisa de rede.

A carteira precisa, e nao ha atalho honesto: comprar a preco de meia hora atras
ensinaria errado justo no lugar onde a licao e sobre dinheiro. Se a rede
falhar, a compra nao acontece e o programa diz por que.
"""

from __future__ import annotations

import logging

from rastreador.coleta import cripto
from rastreador.config import buscar

log = logging.getLogger(__name__)

_exchange = None


class SemPreco(Exception):
    """Nao foi possivel saber quanto o ativo vale agora."""


def normalizar(ativo: str, config: dict) -> str:
    """'trx' e 'TRX' viram 'TRX/USDT'. Quem ja mandou o par completo passa."""
    ativo = ativo.strip().upper()
    if "/" in ativo:
        return ativo
    moeda = str(buscar(config, "professor.carteira.moeda_base", "USDT")).upper()
    return f"{ativo}/{moeda}"


def _conectar(config: dict):
    """Uma conexao so, reaproveitada: o professor fica horas aberto."""
    global _exchange
    if _exchange is None:
        _exchange = cripto.conectar(
            buscar(config, "ativos.cripto.exchange", "binance")
        )
    return _exchange


def agora(ativo: str, config: dict) -> float:
    """Preco atual do ativo. Estoura SemPreco se a corretora nao responder."""
    simbolo = normalizar(ativo, config)
    try:
        cotacao = _conectar(config).fetch_ticker(simbolo)
    except Exception as erro:
        log.warning("Sem preco de %s: %s", simbolo, erro)
        raise SemPreco(simbolo) from erro

    preco = cotacao.get("last") or cotacao.get("close")
    if not preco:
        raise SemPreco(simbolo)
    return float(preco)
