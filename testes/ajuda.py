"""Ferramentas minimas de teste, sem depender de pytest.

O projeto nao tem biblioteca de teste instalada de proposito: sao poucas
verificacoes e elas precisam rodar com o mesmo .venv de sempre, sem instalar
nada. Cada arquivo de teste chama `checar(...)` e no fim `resultado()`.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SAO_PAULO = ZoneInfo("America/Sao_Paulo")

_falhas: list[str] = []
_total = 0


def checar(rotulo: str, obtido, esperado=True) -> None:
    """Compara e registra. Nao interrompe: queremos ver todas as falhas de uma vez."""
    global _total
    _total += 1
    if obtido != esperado:
        _falhas.append(f"{rotulo}\n         esperado {esperado!r}\n         obtido   {obtido!r}")
        print(f"  [FALHOU] {rotulo}")
    else:
        print(f"  [ok] {rotulo}")


def titulo(texto: str) -> None:
    print(f"\n{texto}")


def resultado() -> int:
    """Imprime o resumo e devolve o codigo de saida (0 = tudo certo)."""
    print()
    if _falhas:
        print(f"{len(_falhas)} de {_total} verificacoes falharam:\n")
        for falha in _falhas:
            print(f"  - {falha}")
        return 1
    print(f"{_total} verificacoes, todas ok")
    return 0


def utc(ano: int, mes: int, dia: int, hora: int = 0, minuto: int = 0) -> datetime:
    """Um instante do relogio de Sao Paulo, convertido para UTC.

    Os horarios do config (silencio noturno, hora do placar) sao locais, mas
    tudo que o programa guarda e compara e UTC. Escrever o caso de teste na
    hora local e o que deixa o teste legivel.
    """
    return datetime(ano, mes, dia, hora, minuto, tzinfo=SAO_PAULO).astimezone(timezone.utc)


def banco_em_memoria() -> sqlite3.Connection:
    """Banco vazio com o esquema real, que some quando o teste termina."""
    from rastreador.historico import banco

    conexao = sqlite3.connect(":memory:")
    conexao.row_factory = sqlite3.Row
    conexao.executescript(banco.ESQUEMA)
    return conexao


def preparar_saida() -> None:
    """Evita UnicodeEncodeError no console do Windows com acento e emoji."""
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8", errors="replace")
