"""Executa o backtest das regras sobre historico da Binance.

Uso:
    .venv\\Scripts\\python.exe scripts\\backtest.py
    .venv\\Scripts\\python.exe scripts\\backtest.py --dias 365
    .venv\\Scripts\\python.exe scripts\\backtest.py --ativos BTC/USDT ETH/USDT SOL/USDT
    .venv\\Scripts\\python.exe scripts\\backtest.py --top 10
    .venv\\Scripts\\python.exe scripts\\backtest.py --saida dados/meu_backtest.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from rastreador import backtest  # noqa: E402
from rastreador.coleta.cripto import conectar, listar_top_por_volume  # noqa: E402
from rastreador.config import buscar, carregar, configurar_log  # noqa: E402
from rastreador.historico import conferencia  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Backtest das regras de sinal sobre historico da Binance"
    )
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument(
        "--ativos", nargs="+", metavar="PAR",
        help="Pares a testar (ex: BTC/USDT ETH/USDT). Padrao: lista fixa do config.",
    )
    grupo.add_argument(
        "--top", type=int, metavar="N",
        help="Usa os N maiores por volume + lista fixa do config.",
    )
    parser.add_argument(
        "--dias", type=int, default=730,
        help="Dias de historico a baixar (padrao: 730 = ~2 anos).",
    )
    parser.add_argument(
        "--saida", default="dados/backtest.csv",
        help="Arquivo CSV de saida (padrao: dados/backtest.csv).",
    )
    args = parser.parse_args()

    config = carregar()
    configurar_log(config)

    timeframe = buscar(config, "ativos.cripto.timeframe", "1h")
    exchange_id = buscar(config, "ativos.cripto.exchange", "binance")
    cooldown = float(buscar(config, "alertas.cooldown_horas", 6))
    janelas = list(buscar(config, "historico.checagens_horas", [1, 24, 168]) or [])
    faixa_neutra = {int(h): conferencia.faixa_neutra(config, int(h)) for h in janelas}
    fixos: list[str] = list(buscar(config, "ativos.cripto.lista", []) or [])

    print(f"Conectando em {exchange_id}...")
    exchange = conectar(exchange_id)

    if args.top:
        top = listar_top_por_volume(exchange, args.top)
        ativos = list(dict.fromkeys(fixos + top))
    elif args.ativos:
        ativos = args.ativos
    else:
        ativos = fixos or ["BTC/USDT", "ETH/USDT"]

    print(f"\nBacktest  |  {args.dias} dias  |  {len(ativos)} ativo(s)  |  timeframe {timeframe}")
    print(f"Ativos: {', '.join(ativos)}\n")

    todos: list[pd.DataFrame] = []

    for ativo in ativos:
        print(f"  {ativo}: baixando historico...", end="", flush=True)
        try:
            candles = backtest.buscar_historico(exchange, ativo, timeframe, args.dias)
        except Exception as err:
            print(f" FALHA ({err})")
            continue
        print(f" {len(candles)} candles", end="", flush=True)

        alertas = backtest.detectar_sinais(ativo, candles, config, timeframe, cooldown)
        print(f"  -> {len(alertas)} alertas", end="", flush=True)

        if alertas.empty:
            print()
            continue

        resultados = backtest.conferir(alertas, candles, janelas, faixa_neutra)
        print(f"  -> {len(resultados)} conferencias")
        todos.append(resultados)

    if not todos:
        print("\nNenhum resultado gerado.")
        return 1

    tudo = pd.concat(todos, ignore_index=True)

    print(backtest.relatorio(tudo))

    saida = Path(args.saida)
    saida.parent.mkdir(parents=True, exist_ok=True)
    tudo.to_csv(saida, index=False)
    n_sinais = len(tudo[tudo["horas"] == janelas[0]]) if janelas else len(tudo)
    print(f"\nCSV salvo em: {saida}  ({n_sinais} sinais no total)")  # noqa: E501
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
