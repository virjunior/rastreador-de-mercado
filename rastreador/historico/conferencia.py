"""Confere, depois do fato, se cada alerta acertou.

Um alerta de ALTA acerta se o preco subiu na janela; um de BAIXA acerta se caiu.
Variacao menor que a faixa neutra do config nao conta para nenhum dos lados -
sem isso, ruido de 0,1% viraria "acerto" e o placar mentiria para voce.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from typing import Callable

from rastreador.config import buscar
from rastreador.historico import banco

log = logging.getLogger(__name__)

# Funcao que recebe o alerta e a janela em horas e devolve o preco do ativo
# NAQUELE instante (momento do alerta + janela), nao o preco de agora.
BuscadorDePreco = Callable[[banco.AlertaGravado, int], float | None]


def faixa_neutra(config: dict, horas: int) -> float:
    """Quanto o preco precisa andar, nessa janela, para nao ser considerado parado.

    Faixa fixa nao serve: o preco anda 0,4% numa hora e 6% em sete dias
    (medianas medidas no backtest de 2 anos). Com 1% para tudo, 80% das
    checagens de 1h viravam "neutro" e o placar dessa janela nao dizia nada.

    Aceita numero unico (comportamento antigo) ou um valor por janela.
    """
    bruto = buscar(config, "historico.faixa_neutra_pct", 1.0)
    if isinstance(bruto, dict):
        return float(bruto.get(horas, bruto.get(str(horas), 1.0)))
    return float(bruto)


def julgar(direcao: str, variacao_pct: float, faixa_neutra_pct: float) -> str:
    """Traduz a variacao em acerto, erro ou neutro."""
    if abs(variacao_pct) < faixa_neutra_pct:
        return banco.NEUTRO
    subiu = variacao_pct > 0
    if direcao == "ALTA":
        return banco.ACERTO if subiu else banco.ERRO
    return banco.ERRO if subiu else banco.ACERTO


def conferir_pendentes(
    conexao: sqlite3.Connection,
    buscar_preco: BuscadorDePreco,
    config: dict,
) -> dict[str, int]:
    """Percorre as janelas do config e confere todos os alertas ja maduros."""
    janelas = buscar(config, "historico.checagens_horas", [1, 24, 168]) or []

    resumo = {banco.ACERTO: 0, banco.ERRO: 0, banco.NEUTRO: 0}

    for horas in janelas:
        horas = int(horas)
        faixa = faixa_neutra(config, horas)
        pendentes = banco.alertas_aguardando_checagem(conexao, horas)
        if not pendentes:
            continue

        conferidos = 0
        for alerta in pendentes:
            # O preco tem que ser o do instante alvo. Se a checagem atrasar
            # porque o computador ficou desligado, o preco continua o certo.
            try:
                preco_alvo = buscar_preco(alerta, horas)
            except Exception as erro:
                log.warning("Sem preco de %s em +%dh: %s", alerta.ativo, horas, erro)
                continue

            if not preco_alvo or not alerta.preco:
                continue

            variacao = (preco_alvo / alerta.preco - 1) * 100
            veredito = julgar(alerta.direcao, variacao, faixa)
            banco.gravar_checagem(
                conexao, alerta.id, horas, preco_alvo, round(variacao, 4), veredito
            )
            resumo[veredito] += 1
            conferidos += 1

        log.info("Checagem de %dh: %d de %d alertas conferidos",
                 horas, conferidos, len(pendentes))

    total = sum(resumo.values())
    if total:
        log.info(
            "Conferencia: %d acertos, %d erros, %d neutros",
            resumo[banco.ACERTO], resumo[banco.ERRO], resumo[banco.NEUTRO],
        )
    return resumo


def idade_horas(momento: datetime) -> float:
    return (datetime.now(timezone.utc) - momento).total_seconds() / 3600
