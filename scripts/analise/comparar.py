"""Compara dois backtests: a regra nova melhorou mesmo?

    .venv\\Scripts\\python.exe scripts\\analise\\comparar.py antigo.csv novo.csv

Sem argumento, compara dados/backtest_top10.csv com dados/backtest_v2.csv.

Duas perguntas que a taxa de acerto sozinha NAO responde:
  1. os sinais batem a base do mercado, ou so pegaram carona nela?
  2. a melhora aparece na 2a metade, que nao guiou o ajuste?

E uma terceira que decide tudo: quanto o sinal captura de movimento. Taxa de
acerto alta com movimento medio negativo significa acertar muitas vezes pouco
e errar poucas vezes muito - o que perde dinheiro.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pandas as pd  # noqa: E402

from rastreador.config import RAIZ  # noqa: E402


def preparar(caminho: Path) -> pd.DataFrame:
    d = pd.read_csv(caminho)
    d["momento"] = pd.to_datetime(d["momento"])
    d["sinal"] = d["direcao"].map({"ALTA": 1, "BAIXA": -1})
    d["acertou"] = (d["sinal"] * d["variacao_pct"]) > 0
    corte = d["momento"].min() + (d["momento"].max() - d["momento"].min()) / 2
    d["metade"] = (d["momento"] < corte).map({True: "1a", False: "2a"})
    return d


def vantagem_media(g: pd.DataFrame) -> float:
    """Media da vantagem sobre a base, entre ALTA e BAIXA."""
    base_alta = (g["variacao_pct"] > 0).mean() * 100
    vantagens = []
    for direcao, gd in g.groupby("direcao"):
        base = base_alta if direcao == "ALTA" else 100 - base_alta
        vantagens.append(gd["acertou"].mean() * 100 - base)
    return sum(vantagens) / len(vantagens) if vantagens else 0.0


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analisador.add_argument("antigo", nargs="?",
                            default=str(RAIZ / "dados" / "backtest_top10.csv"))
    analisador.add_argument("novo", nargs="?",
                            default=str(RAIZ / "dados" / "backtest_v2.csv"))
    args = analisador.parse_args()

    caminhos = []
    for bruto in (args.antigo, args.novo):
        caminho = Path(bruto)
        caminho = caminho if caminho.is_absolute() else RAIZ / caminho
        if not caminho.exists():
            print(f"Nao achei {caminho}")
            return 1
        caminhos.append(caminho)

    antigo, novo = (preparar(c) for c in caminhos)
    versoes = (("antigo", antigo), ("novo", novo))
    print(f"\nantigo: {caminhos[0].name} ({len(antigo)//3:,} sinais)")
    print(f"novo  : {caminhos[1].name} ({len(novo)//3:,} sinais)")

    print("\n" + "=" * 78)
    print("1. VANTAGEM SOBRE A BASE DO MERCADO  (o numero que decide)")
    print("=" * 78)
    for h in (1, 24, 168):
        print(f"\n  +{h}h")
        for nome, d in versoes:
            g = d[d["horas"] == h]
            if g.empty:
                continue
            base_alta = (g["variacao_pct"] > 0).mean() * 100
            linha = f"    {nome:<7}"
            for direcao in ("ALTA", "BAIXA"):
                gd = g[g["direcao"] == direcao]
                if gd.empty:
                    continue
                taxa = gd["acertou"].mean() * 100
                base = base_alta if direcao == "ALTA" else 100 - base_alta
                linha += (f"   {direcao} {taxa:5.1f}% "
                          f"(base {base:4.1f}%, vantagem {taxa-base:+5.1f}pp)")
            print(linha)

    print("\n" + "=" * 78)
    print("2. A MELHORA APARECE NA 2a METADE?")
    print("=" * 78)
    print("Se so a 1a metade melhorou, o ajuste foi feito sob medida para o passado.\n")
    for h in (1, 24):
        print(f"  +{h}h")
        for metade in ("1a", "2a"):
            linha = f"    {metade} metade "
            for nome, d in versoes:
                g = d[(d["horas"] == h) & (d["metade"] == metade)]
                linha += f"  {nome}: {vantagem_media(g):+5.2f}pp " if not g.empty else ""
            print(linha)
        print()

    print("=" * 78)
    print("3. QUANTO O SINAL CAPTURA DE MOVIMENTO")
    print("=" * 78)
    print("Media por operacao. Taxa de corretora come ~0,1% (entrada + saida):")
    print("abaixo disso o sinal nao paga nem o custo de existir.\n")
    for h in (1, 24, 168):
        linha = f"  +{h:>3}h  "
        for nome, d in versoes:
            g = d[d["horas"] == h]
            if g.empty:
                continue
            linha += f"  {nome}: {(g['sinal'] * g['variacao_pct']).mean():+.3f}%  "
        print(linha)

    print("\n" + "=" * 78)
    print("4. SINAIS 'FORTE' VALEM MAIS?  (no novo)")
    print("=" * 78)
    for h in (1, 24, 168):
        g = novo[novo["horas"] == h]
        forte = g[g["score"].abs() >= 0.60]
        resto = g[g["score"].abs() < 0.60]
        if forte.empty or resto.empty:
            continue
        print(f"  +{h:>3}h  forte {forte['acertou'].mean()*100:5.1f}% "
              f"({len(forte):>5} casos)   resto {resto['acertou'].mean()*100:5.1f}% "
              f"({len(resto):>5} casos)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
