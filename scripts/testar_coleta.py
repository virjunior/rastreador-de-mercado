"""Teste da etapa 2: busca dados reais e mostra um resumo na tela.

Uso:  .venv\\Scripts\\python.exe scripts\\testar_coleta.py
Nao envia nada, nao grava nada: so verifica se as fontes estao respondendo.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador.coleta import acoes, cripto, sentimento  # noqa: E402
from rastreador.config import carregar, configurar_log  # noqa: E402


def main() -> int:
    config = carregar()
    configurar_log(config)

    print("\n=== CRIPTO ===")
    dados_cripto = cripto.coletar(config)
    for simbolo, tabela in list(dados_cripto.items())[:10]:
        ultimo = tabela["fechamento"].iloc[-1]
        primeiro = tabela["fechamento"].iloc[0]
        variacao = (ultimo / primeiro - 1) * 100
        print(f"  {simbolo:<14} {ultimo:>14,.4f}  {len(tabela):>4} candles  "
              f"periodo: {variacao:+.1f}%")
    if len(dados_cripto) > 10:
        print(f"  ... e mais {len(dados_cripto) - 10} pares")

    print("\n=== ACOES E INDICES ===")
    dados_acoes = acoes.coletar(config)
    for ticker, tabela in dados_acoes.items():
        ultimo = tabela["fechamento"].iloc[-1]
        print(f"  {ticker:<14} {ultimo:>14,.2f}  {len(tabela):>4} candles")
    if not dados_acoes:
        print("  (nenhum - grupo desligado no config)")

    print("\n=== SENTIMENTO ===")
    indice = sentimento.coletar(config)
    if indice:
        variacao = f" ({indice.variacao:+d} vs ontem)" if indice.variacao is not None else ""
        print(f"  Medo e ganancia: {indice.valor} - {indice.classificacao}{variacao}")
    else:
        print("  (nao disponivel)")

    total = len(dados_cripto) + len(dados_acoes)
    print(f"\nResultado: {total} ativos com historico carregado.")
    return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())
