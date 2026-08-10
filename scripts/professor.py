"""Deixa o bot professor escutando, ate voce fechar a janela.

Uso:
    .venv\\Scripts\\python.exe scripts\\professor.py
    .venv\\Scripts\\python.exe scripts\\professor.py --uma-vez
    .venv\\Scripts\\python.exe scripts\\professor.py --espera 5

E uma segunda janela, ao lado do rodar.bat. Sao dois programas mesmo: se este
aqui quebrar, os alertas continuam chegando normalmente.

Ao contrario do rastreador, que acorda de 15 em 15 minutos, este fica pendurado
na conexao esperando novidade (long polling). E o que faz o clique no botao ser
respondido na hora, sem ficar batendo na API.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from professor import banco, devolutiva, escuta, placar, quiz  # noqa: E402
from rastreador.alertas import formato  # noqa: E402
from professor import telegram as conversa  # noqa: E402
from professor.config import carregar_segredos  # noqa: E402
from rastreador.config import buscar, carregar, configurar_log  # noqa: E402

log = logging.getLogger("professor")

LARGURA = 62


def argumentos() -> argparse.Namespace:
    analisador = argparse.ArgumentParser(
        description="Deixa o bot professor escutando os botoes do quiz."
    )
    analisador.add_argument(
        "--uma-vez", action="store_true",
        help="escuta uma vez so e sai (util para testar)",
    )
    analisador.add_argument(
        "--espera", type=int, default=25, metavar="SEG",
        help="segundos que o Telegram segura a conexao esperando novidade (padrao: 25)",
    )
    return analisador.parse_args()


def _quiz_do_dia(conexao, segredos, config) -> None:
    """Manda a pergunta do dia se ela ainda nao saiu.

    So marca como enviada quando ela de fato saiu: sem alerta novo para
    perguntar, tenta de novo na volta seguinte em vez de perder o dia.
    """
    agora = datetime.now(timezone.utc)
    if not quiz.deve_perguntar(conexao, config, agora):
        return

    palpite_id = quiz.perguntar(conexao, segredos.token, segredos.chat_id, config, agora)
    if palpite_id is None:
        return

    quiz.marcar_perguntado(conexao, config, agora)
    print(f"{datetime.now():%H:%M:%S}  quiz do dia enviado (pergunta #{palpite_id})")


def _resultados(conexao, segredos, config) -> None:
    """Devolve o resultado dos palpites cuja janela ja foi conferida.

    Quem confere e o rastreador, na rodada dele. Aqui so se le o que ele
    gravou - por isso pode rodar em toda volta sem pesar.
    """
    quantos = devolutiva.entregar_pendentes(
        conexao, segredos.token, segredos.chat_id, config
    )
    if quantos:
        print(f"{datetime.now():%H:%M:%S}  {quantos} resultado(s) entregue(s)")


def _placar_semanal(conexao, segredos, config) -> None:
    """Manda o placar do aluno se o da semana ainda nao saiu."""
    agora = datetime.now(timezone.utc)
    if not placar.deve_enviar(conexao, config, agora):
        return

    dias = int(buscar(config, "professor.placar.dias", 7))
    texto = formato.placar(placar.texto(conexao, config, dias))
    if conversa.enviar(segredos.token, segredos.chat_id, texto) is None:
        return  # tenta de novo na volta seguinte

    placar.marcar_enviado(conexao, config, agora)
    print(f"{datetime.now():%H:%M:%S}  placar do aluno enviado")


def main() -> int:
    args = argumentos()
    config = carregar()
    configurar_log(config)

    segredos = carregar_segredos()
    if not segredos.pronto:
        print()
        print("Falta o bot do professor no .env.")
        print()
        print("  1. No Telegram, fale com @BotFather e mande /newbot")
        print("  2. Cole o token em TELEGRAM_PROFESSOR_TOKEN, no arquivo .env")
        print("  3. Abra a conversa com o bot novo e aperte INICIAR")
        print()
        print("O chat_id e o mesmo dos alertas: ja vem do TELEGRAM_CHAT_ID.")
        return 1

    conexao = banco.conectar(config)
    try:
        contagem = banco.contar(conexao)
        print()
        print("PROFESSOR - escutando")
        print(f"Perguntas ja feitas: {contagem['perguntas']}  |  "
              f"respondidas: {contagem['respondidos']}")
        print("Ctrl+C encerra.")

        while True:
            try:
                quantos = escuta.uma_rodada(conexao, segredos, config, args.espera)
                _quiz_do_dia(conexao, segredos, config)
                _resultados(conexao, segredos, config)
                _placar_semanal(conexao, segredos, config)
            except conversa.ConflitoDeEscuta as erro:
                print(f"\n!! {erro}")
                return 1
            except KeyboardInterrupt:
                raise
            except Exception as erro:  # rede caiu, Telegram fora do ar...
                log.exception("Falha na volta do laco")
                print(f"!! {type(erro).__name__}: {erro}  (continuo tentando)")
                quantos = 0

            if quantos:
                print(f"{datetime.now():%H:%M:%S}  {quantos} evento(s)")
            if args.uma_vez:
                print("Fim (--uma-vez).")
                return 0
    except KeyboardInterrupt:
        print("\nEncerrado.")
        return 0
    finally:
        conexao.close()


if __name__ == "__main__":
    raise SystemExit(main())
