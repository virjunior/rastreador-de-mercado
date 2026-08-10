"""O protocolo dos botoes do quiz: o que vai colado em cada um.

Modulo proprio, e nao dentro de escuta.py, para quebrar o circulo: quem MONTA
os botoes (quiz.py) e quem LE o clique (escuta.py) precisam concordar no mesmo
formato, mas nao devem depender um do outro.

Formato: "palpite:<id do palpite>:<escolha>", dentro dos 64 bytes que o
Telegram admite em callback_data.
"""

from __future__ import annotations

from professor import banco

PREFIXO_PALPITE = "palpite"
PREFIXO_AULA = "aula"

# Texto do botao, escrito como a pergunta e feita: "mais alto ou mais baixo?"
ROTULO = {
    "sobe": "vai subir",
    "cai": "vai cair",
    "nao_sei": "não faço ideia",
}


def botoes_do_palpite(palpite_id: int) -> list[tuple[str, str]]:
    """Os tres botoes da pergunta, ja com o id colado em cada um."""
    return [
        (ROTULO[escolha], f"{PREFIXO_PALPITE}:{palpite_id}:{escolha}")
        for escolha in banco.PALPITES
    ]


def ler_palpite(dado: str) -> tuple[int, str] | None:
    """Desmonta o que veio colado no botao. None se nao for do quiz."""
    partes = dado.split(":")
    if len(partes) != 3 or partes[0] != PREFIXO_PALPITE or not partes[1].isdigit():
        return None
    if partes[2] not in banco.PALPITES:
        return None
    return int(partes[1]), partes[2]


def botao_proxima_aula(numero_lido: int) -> list[tuple[str, str]]:
    """O botao que fecha uma aula e destrava a seguinte.

    Leva o numero da aula LIDA, nao o proximo: assim reapertar o botao de uma
    aula antiga nao empurra o aluno para frente duas vezes.
    """
    return [("Entendi — próxima aula", f"{PREFIXO_AULA}:{numero_lido}:proxima")]


def ler_aula(dado: str) -> int | None:
    """Numero da aula que o botao fecha, ou None se o botao nao for de aula."""
    partes = dado.split(":")
    if len(partes) != 3 or partes[0] != PREFIXO_AULA or not partes[1].isdigit():
        return None
    if partes[2] != "proxima":
        return None
    return int(partes[1])
