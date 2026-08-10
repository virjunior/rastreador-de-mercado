"""Teste da etapa 3: coleta dados reais e mostra os sinais que sairiam agora.

Uso:  .venv\\Scripts\\python.exe scripts\\testar_sinais.py
Nao envia nada e nao grava nada - so mostra na tela o que o programa concluiu.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador import regras  # noqa: E402
from rastreador.coleta import cripto, sentimento  # noqa: E402
from rastreador.config import buscar, carregar, configurar_log  # noqa: E402


def linha(sinal: regras.Sinal) -> str:
    marca = {"ALTA": "[+]", "BAIXA": "[-]", "NEUTRO": "[ ]"}[sinal.direcao]
    return (f"{marca} {sinal.ativo:<14} {sinal.direcao:<7} {sinal.forca:<9} "
            f"score {sinal.score:+.2f}   {sinal.preco:>12,.4f}")


def main() -> int:
    config = carregar()
    configurar_log(config)

    timeframe = buscar(config, "ativos.cripto.timeframe", "1h")
    historico = cripto.coletar(config)
    indice = sentimento.coletar(config)

    sinais = regras.avaliar_todos(historico, config, timeframe)
    sinais = regras.filtrar_por_sentimento(sinais, indice, config)

    disparados = [s for s in sinais if s.alerta]
    neutros = [s for s in sinais if not s.alerta]

    print(f"\n=== SINAIS QUE VIRARIAM ALERTA ({len(disparados)} de {len(sinais)}) ===")
    for sinal in disparados:
        print(linha(sinal))
        for motivo in sinal.motivos:
            print(f"      - {motivo}")

    print(f"\n=== SEM SINAL ({len(neutros)}) ===")
    for sinal in neutros:
        print(linha(sinal))

    limiar = buscar(config, "sinais.limiar_alta", 0.20)
    proporcao = len(disparados) / len(sinais) * 100 if sinais else 0
    print(f"\nLimiar atual: +/-{limiar}. "
          f"{proporcao:.0f}% dos ativos gerariam alerta nesta rodada.")
    if indice:
        print(f"Medo e ganancia: {indice.valor} ({indice.classificacao})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
