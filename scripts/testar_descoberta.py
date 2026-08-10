"""Teste da etapa 4: procura moedas novas em movimento e mostra a nota de risco.

Uso:  .venv\\Scripts\\python.exe scripts\\testar_descoberta.py
Nao envia nada. A primeira execucao demora mais porque monta o cache de 24h.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador.coleta import descoberta  # noqa: E402
from rastreador.config import buscar, carregar, carregar_segredos, configurar_log  # noqa: E402


def main() -> int:
    config = carregar()
    configurar_log(config)
    segredos = carregar_segredos()

    filtros = buscar(config, "descoberta.filtros", {})
    print("\nFiltros em uso:")
    print(f"  market cap entre US$ {filtros.get('market_cap_min_usd', 0)/1e6:.1f}M "
          f"e US$ {filtros.get('market_cap_max_usd', 0)/1e6:.0f}M")
    print(f"  volume 24h minimo: US$ {filtros.get('volume_24h_min_usd', 0)/1e6:.2f}M")
    print(f"  idade minima: {filtros.get('idade_minima_dias')} dias   "
          f"exchanges minimas: {filtros.get('exchanges_minimas')}")
    print(f"  alta minima em 7 dias: {filtros.get('variacao_7d_min_pct')}%")

    achados = descoberta.coletar(config, segredos.coingecko_api_key)

    print(f"\n=== MOEDAS ENCONTRADAS ({len(achados)}) ===")
    if not achados:
        print("  Nenhuma moeda passou nos filtros e na nota de risco desta vez.")
        print("  Isso e normal: os filtros sao propositalmente exigentes.")
        return 0

    for moeda in achados:
        print(f"\n  {moeda.nome} ({moeda.simbolo.upper()})")
        print(f"    preco US$ {moeda.preco:,.6f}   "
              f"24h {moeda.variacao_24h:+.1f}%   7d {moeda.variacao_7d:+.1f}%")
        print(f"    market cap US$ {moeda.market_cap/1e6:,.1f}M   "
              f"volume 24h US$ {moeda.volume_24h/1e6:,.1f}M")
        print(f"    {moeda.dias_de_vida} dias de mercado   "
              f"{moeda.exchanges} exchanges")
        print(f"    RISCO {moeda.nota_risco}/100 - {moeda.classificacao_risco}")
        for fator in moeda.fatores_risco:
            print(f"      ! {fator}")
        print(f"    {moeda.url}")

    print("\nLembrete: nota de risco olha so dados de mercado. Ela nao ve contrato")
    print("malicioso, carteira concentrada nem equipe anonima. Nao e recomendacao.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
