"""Silencio noturno: quando o programa pode incomodar.

O cooldown por ativo e o teto diario ficam em principal.py, na hora de gravar.
Aqui e so a decisao de entregar ou nao agora — o alerta ja foi gravado de
qualquer jeito, porque o placar precisa dele mesmo que voce nao seja avisado.
"""

from __future__ import annotations

from datetime import datetime, time

from rastreador.config import buscar, fuso


def _hora(texto: str, padrao: time) -> time:
    try:
        hora, _, minuto = str(texto).partition(":")
        return time(int(hora), int(minuto or 0))
    except (TypeError, ValueError):
        return padrao


def em_silencio(config: dict, agora: datetime) -> bool:
    """Estamos dentro da faixa de silencio, no fuso do usuario?"""
    if not buscar(config, "alertas.silencio_noturno.ativo", False):
        return False

    inicio = _hora(buscar(config, "alertas.silencio_noturno.inicio", "23:00"), time(23))
    fim = _hora(buscar(config, "alertas.silencio_noturno.fim", "07:00"), time(7))
    agora_local = agora.astimezone(fuso(config)).time()

    if inicio <= fim:  # faixa dentro do mesmo dia
        return inicio <= agora_local < fim
    return agora_local >= inicio or agora_local < fim  # atravessa a meia-noite


def acumula_no_silencio(config: dict) -> bool:
    """No fim do silencio os alertas guardados saem, ou sao descartados?"""
    return bool(buscar(config, "alertas.silencio_noturno.acumular", True))
