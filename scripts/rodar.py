"""Executa uma rodada completa do rastreador.

Uso:
    .venv\\Scripts\\python.exe scripts\\rodar.py
    .venv\\Scripts\\python.exe scripts\\rodar.py --sem-descoberta   (mais rapido)

E este script que a tarefa agendada do Windows vai chamar na etapa 6.
Ainda nao envia nada: grava no banco e em dados/alertas.txt.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador import principal  # noqa: E402
from rastreador.config import carregar, configurar_log  # noqa: E402


def main() -> int:
    config = carregar()
    configurar_log(config)

    resultado = principal.rodar_uma_vez(
        config, com_descoberta="--sem-descoberta" not in sys.argv
    )

    print(f"\nAtivos avaliados........: {resultado.sinais_avaliados}")
    print(f"Alertas gravados........: {len(resultado.alertas_novos)}"
          f" (sendo {resultado.moedas_novas} de moeda nova)")
    print(f"Barrados por cooldown...: {resultado.descartados_cooldown}")
    print(f"Barrados por teto diario: {resultado.descartados_teto}")

    if resultado.em_silencio:
        print("Telegram................: silencio noturno, guardado para depois")
    elif resultado.enviados:
        print(f"Telegram................: {resultado.enviados} enviados")

    if resultado.conferencias and sum(resultado.conferencias.values()):
        conf = resultado.conferencias
        print(f"Alertas conferidos......: {conf.get('acerto', 0)} acertos, "
              f"{conf.get('erro', 0)} erros, {conf.get('neutro', 0)} neutros")

    if resultado.relatorio_semanal:
        print("\n" + resultado.relatorio_semanal)

    print(f"\nDetalhe dos alertas em: dados\\alertas.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
