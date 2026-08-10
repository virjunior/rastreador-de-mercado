"""O padrao achado no backtest vale no futuro, ou so no passado que o gerou?

    .venv\\Scripts\\python.exe scripts\\analise\\validar.py
    .venv\\Scripts\\python.exe scripts\\analise\\validar.py dados\\backtest_v2.csv

Divide o periodo ao meio: a primeira metade ACHA o padrao, a segunda TESTA se
ele se repete. Padrao que so aparece na primeira metade e sobreajuste - com 4
regras e 10 ativos e facil achar pesos que teriam funcionado lindamente no
passado e falham no futuro.

**Este e o script que impede a gente de se enganar.** Rodar sempre antes de
mudar peso ou limiar com base em qualquer coisa vista no dissecar.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pandas as pd  # noqa: E402

from rastreador.config import RAIZ  # noqa: E402

INDICADORES = ["nota_rsi", "nota_macd", "nota_ema", "nota_variacao"]
PADRAO = RAIZ / "dados" / "backtest_v2.csv"


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analisador.add_argument("csv", nargs="?", default=str(PADRAO))
    args = analisador.parse_args()

    caminho = Path(args.csv)
    if not caminho.is_absolute():
        caminho = RAIZ / caminho
    if not caminho.exists():
        print(f"Nao achei {caminho}")
        return 1

    d = pd.read_csv(caminho)
    d["momento"] = pd.to_datetime(d["momento"])
    d["sinal"] = d["direcao"].map({"ALTA": 1, "BAIXA": -1})
    d["acertou"] = (d["sinal"] * d["variacao_pct"]) > 0

    corte = d["momento"].min() + (d["momento"].max() - d["momento"].min()) / 2
    d["metade"] = (d["momento"] < corte).map({True: "1a metade", False: "2a metade"})

    print(f"\n{caminho.name}   corte em {corte:%d/%m/%Y}")
    for nome, g in d.groupby("metade"):
        print(f"  {nome}: {len(g)//3:,} sinais  "
              f"({g['momento'].min():%m/%Y} a {g['momento'].max():%m/%Y})")

    print("\n" + "=" * 76)
    print("A. O INDICADOR APONTA O LADO CERTO?  (nota forte, >= 0.5)")
    print("=" * 76)
    print("Acima de 50% ajuda, abaixo atrapalha. O que importa e REPETIR nas duas.\n")

    for h in (1, 24):
        print(f"  +{h}h")
        print(f"    {'indicador':<16} {'1a metade':>12} {'2a metade':>12}   veredito")
        for indicador in INDICADORES:
            if indicador not in d.columns:
                continue
            taxas = {}
            for nome, g in d[d["horas"] == h].groupby("metade"):
                forte = g[g[indicador].abs() >= 0.5]
                taxas[nome] = (((forte[indicador] * forte["variacao_pct"]) > 0).mean() * 100
                               if len(forte) >= 100 else None)
            a, b = taxas.get("1a metade"), taxas.get("2a metade")
            if a is None or b is None:
                print(f"    {indicador:<16} {'poucos casos':>12}")
                continue
            if (a - 50) * (b - 50) > 0:  # ficaram do mesmo lado dos 50%
                veredito = "consistente" if abs(b - 50) > 1 else "consistente, mas fraco"
            else:
                veredito = "INVERTEU -> era sorte"
            print(f"    {indicador:<16} {a:>11.1f}% {b:>11.1f}%   {veredito}")
        print()

    print("=" * 76)
    print("B. A VANTAGEM DE CADA DIRECAO EXISTE, OU E O MERCADO?")
    print("=" * 76)
    for h in (1, 24):
        print(f"\n  +{h}h")
        for nome, g in d[d["horas"] == h].groupby("metade"):
            base_alta = (g["variacao_pct"] > 0).mean() * 100
            for direcao, gd in g.groupby("direcao"):
                taxa = gd["acertou"].mean() * 100
                base = base_alta if direcao == "ALTA" else 100 - base_alta
                print(f"    {nome}  {direcao:<6} {taxa:5.1f}%   base {base:5.1f}%   "
                      f"vantagem {taxa-base:+5.1f} pp")

    print("\n" + "=" * 76)
    print("C. OS ATIVOS RUINS CONTINUAM RUINS?")
    print("=" * 76)
    tabela = d[d["horas"] == 1].pivot_table(
        index="ativo", columns="metade", values="acertou",
        aggfunc=lambda s: s.mean() * 100,
    )
    if {"1a metade", "2a metade"} <= set(tabela.columns):
        tabela["diferenca"] = tabela["2a metade"] - tabela["1a metade"]
        print(tabela.round(1).sort_values("1a metade").to_string())
    print("\n  So e padrao se ficar abaixo de 50 nas DUAS colunas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
