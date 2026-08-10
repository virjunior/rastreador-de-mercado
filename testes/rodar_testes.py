"""Roda todos os testes de uma vez.

    .venv\\Scripts\\python.exe testes\\rodar_testes.py

Devolve 0 se tudo passou. Nao acessa internet, banco real nem Telegram, entao
pode ser rodado a qualquer hora, inclusive com o rodar.bat aberto.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQUIVOS = sorted(
    caminho for caminho in (RAIZ / "testes").glob("testar_*.py")
)


def main() -> int:
    falharam: list[str] = []

    for arquivo in ARQUIVOS:
        # flush: sem isso o cabecalho fica no buffer e aparece depois da saida
        # do proprio teste, que escreve direto no console
        print("\n" + "=" * 66, flush=True)
        print(f"  {arquivo.name}", flush=True)
        print("=" * 66, flush=True)
        processo = subprocess.run(
            [sys.executable, str(arquivo)], cwd=RAIZ, text=True
        )
        if processo.returncode != 0:
            falharam.append(arquivo.name)

    print("\n" + "=" * 66)
    if falharam:
        print(f"  FALHOU: {', '.join(falharam)}")
        return 1
    print(f"  Tudo certo ({len(ARQUIVOS)} arquivos de teste)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
