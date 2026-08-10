"""Disseca um CSV de backtest: qual regra tem poder preditivo, se e que alguma tem.

    .venv\\Scripts\\python.exe scripts\\analise\\dissecar.py
    .venv\\Scripts\\python.exe scripts\\analise\\dissecar.py dados\\backtest_v2.csv

Nao altera nada: so le o CSV e imprime.

A pergunta central e "o indicador antecede o movimento?", nao "o alerta
acertou?". Um sinal pode acertar 52% so porque o mercado subiu 52% do tempo -
por isso a secao 1 mede a base antes de qualquer outra coisa.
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


def carregar(caminho: Path) -> pd.DataFrame:
    d = pd.read_csv(caminho)
    d["subiu"] = d["variacao_pct"] > 0
    d["sinal"] = d["direcao"].map({"ALTA": 1, "BAIXA": -1})
    # Acerto sem faixa neutra: o sinal apontou o lado certo do movimento?
    d["acertou"] = (d["sinal"] * d["variacao_pct"]) > 0
    d["favor"] = d["sinal"] * d["variacao_pct"]
    return d


def secao(titulo: str) -> None:
    print("\n" + "=" * 74)
    print(titulo)
    print("=" * 74)


def main() -> int:
    analisador = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analisador.add_argument("csv", nargs="?", default=str(PADRAO),
                            help=f"CSV do backtest (padrao: {PADRAO})")
    args = analisador.parse_args()

    caminho = Path(args.csv)
    if not caminho.is_absolute():
        caminho = RAIZ / caminho
    if not caminho.exists():
        print(f"Nao achei {caminho}")
        print("Rode antes: .venv\\Scripts\\python.exe scripts\\backtest.py --top 10")
        return 1

    d = carregar(caminho)
    print(f"\n{caminho.name}: {len(d):,} linhas = {len(d)//3:,} sinais x 3 janelas")
    print(f"periodo: {d['momento'].min()[:10]} a {d['momento'].max()[:10]}   "
          f"ativos: {d['ativo'].nunique()}")

    secao("1. O MERCADO SUBIU OU CAIU?  (a base de comparacao)")
    print("Se o mercado subiu em 55% das horas, um sinal de ALTA acerta 55% sem saber nada.")
    for h, g in d.groupby("horas"):
        print(f"  +{h:>3}h: preco subiu em {g['subiu'].mean()*100:5.1f}% dos casos   "
              f"(variacao media {g['variacao_pct'].mean():+.2f}%)")

    secao("2. OS SINAIS BATEM ESSA BASE?")
    for h, g in d.groupby("horas"):
        base_alta = g["subiu"].mean() * 100
        print(f"\n  +{h}h  (por acaso: ALTA {base_alta:.1f}%, BAIXA {100-base_alta:.1f}%)")
        for direcao, gd in g.groupby("direcao"):
            taxa = gd["acertou"].mean() * 100
            base = base_alta if direcao == "ALTA" else 100 - base_alta
            vantagem = taxa - base
            marca = ("  <-- ganha da base" if vantagem > 1
                     else "  <-- perde" if vantagem < -1 else "")
            print(f"    {direcao:<6} {taxa:5.1f}%  ({len(gd):>5} casos)  "
                  f"vantagem {vantagem:+5.1f} pp{marca}")

    secao("3. CADA INDICADOR ISOLADO PREVE ALGUMA COISA?")
    print("Correlacao entre a nota do indicador e o que o preco fez depois.")
    print("Positiva = nota alta antecede alta. Zero = nao preve nada.\n")
    print(f"  {'indicador':<16} {'+1h':>10} {'+24h':>10} {'+7d':>10}")
    for indicador in INDICADORES:
        if indicador not in d.columns:
            continue
        linha = f"  {indicador:<16}"
        for h in (1, 24, 168):
            g = d[d["horas"] == h]
            # Spearman feito na mao (Pearson sobre os postos) para nao exigir scipy
            linha += f" {g[indicador].rank().corr(g['variacao_pct'].rank()):>+10.4f}"
        print(linha)
    print("\n  Referencia: |0.05| ja e fraco; |0.02| e ruido.")

    secao("4. NOTA FORTE DO INDICADOR ACERTA MAIS QUE NOTA FRACA?")
    for h in (1, 24):
        g = d[d["horas"] == h]
        print(f"\n  +{h}h")
        for indicador in INDICADORES:
            if indicador not in d.columns:
                continue
            forte = g[g[indicador].abs() >= 0.5]
            fraca = g[(g[indicador].abs() > 0) & (g[indicador].abs() < 0.5)]
            if len(forte) < 30 or len(fraca) < 30:
                print(f"    {indicador:<16} casos insuficientes")
                continue
            af = ((forte[indicador] * forte["variacao_pct"]) > 0).mean() * 100
            ac = ((fraca[indicador] * fraca["variacao_pct"]) > 0).mean() * 100
            print(f"    {indicador:<16} forte {af:5.1f}% ({len(forte):>5})   "
                  f"fraca {ac:5.1f}% ({len(fraca):>5})   diferenca {af-ac:+5.1f} pp")

    secao("5. SCORE ALTO ACERTA MAIS QUE SCORE BAIXO?")
    for h in (1, 24, 168):
        g = d[d["horas"] == h]
        faixas = pd.cut(g["score"].abs(), [0.2, 0.3, 0.4, 0.5, 1.0], right=False)
        print(f"\n  +{h}h")
        for faixa, linha in g.groupby(faixas, observed=True).agg(
            casos=("acertou", "size"),
            acerto=("acertou", lambda s: s.mean() * 100),
            favor=("favor", "mean"),
        ).iterrows():
            print(f"    |score| {str(faixa):<12} {linha['acerto']:5.1f}%  "
                  f"({int(linha['casos']):>5} casos)  movimento medio "
                  f"{linha['favor']:+.2f}%")

    secao("6. A FAIXA NEUTRA FAZ SENTIDO EM CADA JANELA?")
    print("Quanto o preco costuma andar (mediana do |movimento|):\n")
    for h, g in d.groupby("horas"):
        print(f"  +{h:>3}h: mediana {g['variacao_pct'].abs().median():5.2f}%   "
              f"com faixa de 1%, {(g['variacao_pct'].abs() < 1).mean()*100:4.1f}% "
              f"viram neutro")

    secao("7. ACERTO POR ATIVO  (+1h)")
    g = d[d["horas"] == 1]
    print(g.groupby("ativo").agg(
        casos=("acertou", "size"), acerto=("acertou", lambda s: s.mean() * 100)
    ).sort_values("acerto").round(1).to_string())
    print("\n  Abaixo de 50% = o sinal aponta o lado errado com mais frequencia.")
    print("  Antes de concluir qualquer coisa daqui, rode o validar.py:")
    print("  ativo que so e ruim em um pedaco do periodo era sorte, nao padrao.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
