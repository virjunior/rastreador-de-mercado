"""Confere se o bot do Telegram esta pronto e manda uma mensagem de teste.

Uso:
    .venv\\Scripts\\python.exe scripts\\testar_telegram.py
    .venv\\Scripts\\python.exe scripts\\testar_telegram.py --previa

Passos que ele faz por voce:
    1. le TELEGRAM_TOKEN do .env e confirma que o token vale
    2. se TELEGRAM_CHAT_ID estiver vazio, descobre olhando quem falou com o bot
    3. manda uma mensagem de teste

Com --previa, em vez da mensagem de teste, reenvia os ultimos alertas reais do
banco: serve para ver na hora como a mensagem esta ficando, sem esperar um
alerta novo. Nada aqui grava no banco nem muda o que ja foi enviado.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador.alertas import formato, telegram  # noqa: E402
from rastreador.config import RAIZ, carregar, carregar_segredos, fuso  # noqa: E402
from rastreador.historico import banco  # noqa: E402

ARQUIVO_ENV = RAIZ / ".env"


def falha(mensagem: str, *dicas: str) -> int:
    print(f"\n[X] {mensagem}")
    for dica in dicas:
        print(f"    {dica}")
    return 1


def _previa(token: str, chat_id: str) -> int:
    """Reenvia o ultimo sinal e a ultima moeda nova, so para ver o formato."""
    config = carregar()
    conexao = banco.conectar(config)
    fuso_local = fuso(config)
    try:
        exemplos = (
            banco.ultimos(conexao, 1, origem="sinal")
            + banco.ultimos(conexao, 1, origem="descoberta")
        )
        if not exemplos:
            return falha("Nao ha alerta nenhum no banco para mostrar.",
                         "Rode uma rodada primeiro: scripts\\rodar.py")

        telegram.enviar(token, chat_id,
                        "<b>PREVIA</b> — alertas ja gravados, reenviados so para "
                        "voce conferir o formato. Nao sao alertas novos.")
        for registro in exemplos:
            if telegram.enviar(token, chat_id, formato.alerta(registro, fuso_local)):
                print(f"[ok] Enviado #{registro.id} ({registro.origem}) — {registro.ativo}")
            else:
                print(f"[X]  Falhou o #{registro.id}")
        print("\nA fila de envio nao foi tocada: nenhum alerta mudou de estado.")
        return 0
    finally:
        conexao.close()


def main() -> int:
    segredos = carregar_segredos()

    print("\nTESTE DO TELEGRAM")
    print("-" * 52)

    if not segredos.telegram_token:
        return falha(
            "TELEGRAM_TOKEN esta vazio.",
            f"Abra {ARQUIVO_ENV}",
            "e cole o token que o @BotFather devolveu.",
        )

    try:
        bot = telegram.testar_token(segredos.telegram_token)
    except Exception as erro:
        return falha(
            f"O token foi recusado: {erro}",
            "Confira se copiou o token inteiro, sem espacos nem aspas.",
        )

    print(f"[ok] Token valido. Bot: @{bot.get('username', '?')}")

    chat_id = segredos.telegram_chat_id
    if not chat_id:
        print("[..] TELEGRAM_CHAT_ID vazio; procurando quem falou com o bot...")
        try:
            chat_id = telegram.descobrir_chat_id(segredos.telegram_token)
        except Exception as erro:
            return falha(f"Nao consegui ler as mensagens do bot: {erro}")

        if not chat_id:
            return falha(
                "Ninguem falou com o bot ainda.",
                f"Abra a conversa com @{bot.get('username', 'seu bot')} no Telegram,",
                "mande qualquer mensagem (um 'oi' basta) e rode este teste de novo.",
            )

        print(f"[ok] Achei o chat_id: {chat_id}")
        print(f"     Cole no {ARQUIVO_ENV}, na linha TELEGRAM_CHAT_ID=")

    if "--previa" in sys.argv:
        return _previa(segredos.telegram_token, chat_id)

    enviado = telegram.enviar(
        segredos.telegram_token,
        chat_id,
        "<b>Rastreador de Mercado</b>\n"
        "Teste de conexao. Se voce esta lendo isto, os alertas vao chegar aqui.\n\n"
        "<i>O programa apenas avisa: nunca compra, vende nem movimenta dinheiro.</i>",
    )

    if not enviado:
        return falha(
            "A mensagem nao foi entregue.",
            "Veja o motivo em logs\\rastreador.log.",
        )

    print("[ok] Mensagem de teste enviada. Confira o Telegram.")
    if not segredos.telegram_chat_id:
        print("\nFalta so colar o TELEGRAM_CHAT_ID no .env para valer nas rodadas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
