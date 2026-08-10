"""Mostra o placar dos alertas ja conferidos e grava o CSV.

Uso:
    .venv\\Scripts\\python.exe scripts\\ver_placar.py          (ultimos 7 dias)
    .venv\\Scripts\\python.exe scripts\\ver_placar.py 30       (ultimos 30 dias)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador.config import carregar, configurar_log  # noqa: E402
from rastreador.historico import banco, relatorio  # noqa: E402


def main() -> int:
    config = carregar()
    configurar_log(config)

    dias = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 7
    conexao = banco.conectar(config)
    try:
        contagem = banco.contar(conexao)
        print(f"\nBanco: {contagem['alertas']} alertas gravados, "
              f"{contagem['checagens']} checagens feitas\n")
        print(relatorio.texto(conexao, dias=dias))

        caminho = relatorio.gerar_csv(conexao, config, dias=dias)
        if caminho:
            print(f"\nCSV gravado em: {caminho.relative_to(Path.cwd())}")
    finally:
        conexao.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
