"""Placar semanal: sai uma vez por semana, mesmo com o PC desligado na hora.

O que se protege aqui: antes, o placar so saia se o programa estivesse rodando
dentro dos 15 minutos seguintes a hora marcada. Com o PC desligado nesse
intervalo, a semana inteira passava sem relatorio e ninguem tentava de novo.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador.historico import banco, relatorio  # noqa: E402
from testes.ajuda import banco_em_memoria, checar, resultado, titulo, utc  # noqa: E402

CONFIG = {
    "geral": {"fuso_horario": "America/Sao_Paulo"},
    "historico": {"relatorio_semanal": {"ativo": True, "dia": "domingo", "hora": "18:00"}},
}
# 09/08/2026 e um domingo.
DOMINGO = (2026, 8, 9)


def main() -> int:
    titulo("horario_alvo: qual foi o ultimo 'domingo 18:00' que ja passou")
    casos = [
        ("domingo 17:00 -> o domingo anterior", utc(*DOMINGO, 17), utc(2026, 8, 2, 18)),
        ("domingo 18:01 -> hoje mesmo", utc(*DOMINGO, 18, 1), utc(*DOMINGO, 18)),
        ("terca 10:00 -> o domingo passado", utc(2026, 8, 11, 10), utc(*DOMINGO, 18)),
        ("sabado 23:00 -> ainda o domingo passado", utc(2026, 8, 15, 23), utc(*DOMINGO, 18)),
    ]
    for rotulo, agora, esperado in casos:
        checar(rotulo, relatorio.horario_alvo(CONFIG, agora), esperado)

    titulo("deve_gerar_placar: uma vez por semana, nem mais nem menos")
    conexao = banco_em_memoria()
    segunda = utc(2026, 8, 10, 9)

    checar("primeira execucao gera de imediato",
           relatorio.deve_gerar_placar(conexao, CONFIG, segunda))
    relatorio.marcar_placar_gerado(conexao, CONFIG, segunda)

    checar("nao repete na rodada seguinte",
           relatorio.deve_gerar_placar(conexao, CONFIG, segunda), False)
    checar("nao repete no meio da semana",
           relatorio.deve_gerar_placar(conexao, CONFIG, utc(2026, 8, 13, 20)), False)
    checar("domingo 17:59 ainda nao e hora",
           relatorio.deve_gerar_placar(conexao, CONFIG, utc(2026, 8, 16, 17, 59)), False)
    checar("domingo 18:03 gera",
           relatorio.deve_gerar_placar(conexao, CONFIG, utc(2026, 8, 16, 18, 3)))
    checar("PC ligado so na terca seguinte: gera assim mesmo",
           relatorio.deve_gerar_placar(conexao, CONFIG, utc(2026, 8, 18, 8)))

    desligado = {"geral": {}, "historico": {"relatorio_semanal": {"ativo": False}}}
    checar("desligado no config nao gera",
           relatorio.deve_gerar_placar(conexao, desligado, segunda), False)

    titulo("tabela de estado")
    banco.gravar_estado(conexao, "teste", "a")
    banco.gravar_estado(conexao, "teste", "b")
    checar("gravar duas vezes sobrescreve", banco.ler_estado(conexao, "teste"), "b")
    checar("chave inexistente devolve o padrao",
           banco.ler_estado(conexao, "nao_existe", "padrao"), "padrao")

    conexao.close()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
