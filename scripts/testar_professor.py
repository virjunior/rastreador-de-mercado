"""Confere o bot professor: token, chat e uma pergunta de verdade no celular.

Uso:
    .venv\\Scripts\\python.exe scripts\\testar_professor.py
    .venv\\Scripts\\python.exe scripts\\testar_professor.py --pergunta

Sem argumento, so confere se o token vale e mostra o placar de palpites.
Com --pergunta, manda uma pergunta de mentira com os tres botoes, para voce
apertar no celular e ver se a resposta chega.

Deixe o scripts\\professor.py rodando na outra janela: e ele quem escuta.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from professor import banco, botoes  # noqa: E402
from professor import telegram as conversa  # noqa: E402
from professor.config import carregar_segredos  # noqa: E402
from rastreador.alertas.telegram import ErroTelegram, testar_token  # noqa: E402
from rastreador.config import carregar  # noqa: E402

PERGUNTA = (
    "🧪 <b>Pergunta de teste</b>\n\n"
    "Não é um alerta de verdade — é só para conferir se os botões funcionam.\n\n"
    "Daqui a 24 horas, o BTC vai estar mais caro ou mais barato?"
)


def main() -> int:
    config = carregar()
    segredos = carregar_segredos()

    if not segredos.token:
        print("Falta TELEGRAM_PROFESSOR_TOKEN no .env.")
        print("Fale com o @BotFather, mande /newbot e cole o token la.")
        return 1

    try:
        bot = testar_token(segredos.token)
    except ErroTelegram as erro:
        print(f"O token nao vale: {erro}")
        return 1
    print(f"Bot..........: @{bot.get('username')} ({bot.get('first_name')})")
    print(f"Chat.........: {segredos.chat_id or '(faltando)'}")

    if not segredos.chat_id:
        print("\nFalta TELEGRAM_CHAT_ID no .env.")
        return 1

    conexao = banco.conectar(config)
    try:
        contagem = banco.contar(conexao)
        print(f"Perguntas....: {contagem['perguntas']}  "
              f"(respondidas: {contagem['respondidos']})")

        if "--pergunta" not in sys.argv:
            print("\nUse --pergunta para mandar uma pergunta de teste no celular.")
            return 0

        # alerta_id fica nulo de proposito: nao e alerta de verdade, e por isso
        # o indice unico da tabela deixa mandar quantas quiser
        palpite_id = banco.abrir(conexao, alerta_id=None)
        mensagem_id = conversa.enviar(
            segredos.token, segredos.chat_id, PERGUNTA,
            botoes=botoes.botoes_do_palpite(palpite_id),
        )
        if mensagem_id is None:
            print("\nNao consegui enviar. Voce ja apertou INICIAR na conversa do bot?")
            return 1

        banco.anotar_mensagem(conexao, palpite_id, mensagem_id)
        print(f"\nPergunta #{palpite_id} enviada. Aperte um botao no celular.")
        print("Com o scripts\\professor.py aberto, a resposta e gravada na hora.")
        print("Rode este script de novo para ver o contador de respondidas subir.")
        return 0
    finally:
        conexao.close()


if __name__ == "__main__":
    raise SystemExit(main())
