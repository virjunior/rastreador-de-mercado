"""Bot professor: recebimento dos cliques, offset do getUpdates e palpites.

Nada aqui toca a rede: `chamar` do Telegram e trocado por uma funcao que
devolve uma resposta de mentira e anota o que foi pedido. O banco e SQLite em
memoria com o esquema real.

O que estes testes protegem e a logica que erra calado: palpite trocado depois
do resultado, offset que nao anda (a fila voltaria para sempre) e o conflito de
dois escutadores, que so aparece como clique sumido.
"""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from professor import banco, botoes, escuta, quiz  # noqa: E402
from professor import telegram as conversa  # noqa: E402
from rastreador.alertas import telegram as telegram_rastreador  # noqa: E402
from rastreador.historico import banco as banco_rastreador  # noqa: E402
from testes.ajuda import (  # noqa: E402
    SAO_PAULO, banco_em_memoria, checar, preparar_saida, resultado, titulo, utc,
)

TOKEN = "token-de-mentira"

CONFIG = {
    "geral": {"fuso_horario": "America/Sao_Paulo"},
    "alertas": {
        "silencio_noturno": {"ativo": True, "inicio": "23:00", "fim": "07:00"},
    },
    "professor": {
        "ativo": True,
        "quiz": {
            "ativo": True, "hora": "09:00", "janela_horas": 24,
            "idade_maxima_horas": 12, "mostrar_aposta_do_programa": True,
        },
    },
}


class SegredosFalsos:
    token = TOKEN
    chat_id = "123456789"
    pronto = True


def preparar_banco():
    """Banco do rastreador com as tabelas do professor por cima."""
    conexao = banco_em_memoria()
    banco.aplicar_esquema(conexao)
    return conexao


class TelegramFalso:
    """Substitui o `chamar` nos dois modulos e guarda o que foi pedido.

    Os dois: o professor importou `chamar` para dentro dele, entao trocar so no
    modulo do rastreador nao teria efeito nenhum.
    """

    def __init__(self, atualizacoes=None, erro=None):
        self.atualizacoes = atualizacoes or []
        self.erro = erro
        self.chamadas: list[tuple[str, dict]] = []
        self._originais = ()

    def __enter__(self):
        self._originais = (telegram_rastreador.chamar, conversa.chamar)
        telegram_rastreador.chamar = self._chamar
        conversa.chamar = self._chamar
        return self

    def __exit__(self, *_):
        telegram_rastreador.chamar, conversa.chamar = self._originais

    def _chamar(self, token, metodo, limite_segundos=20, **parametros):
        self.chamadas.append((metodo, parametros))
        if self.erro:
            raise self.erro
        if metodo == "getUpdates":
            return self.atualizacoes
        if metodo == "sendMessage":
            return {"message_id": 555}
        return {}

    def metodos(self) -> list[str]:
        return [metodo for metodo, _ in self.chamadas]

    def parametros(self, metodo: str) -> dict:
        for nome, parametros in self.chamadas:
            if nome == metodo:
                return parametros
        return {}


def clique_bruto(update_id: int, dado: str, mensagem_id: int = 42) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"cb{update_id}",
            "data": dado,
            "message": {"message_id": mensagem_id, "chat": {"id": 123456789}},
        },
    }


def frase_bruta(update_id: int, texto: str) -> dict:
    return {
        "update_id": update_id,
        "message": {"message_id": update_id, "chat": {"id": 123456789},
                    "text": texto},
    }


# ----------------------------------------------------------------------------

def testar_teclado() -> None:
    titulo("botoes do quiz")
    tres = botoes.botoes_do_palpite(7)
    checar("tres opcoes", len(tres), 3)
    checar("o id vai colado no botao", tres[0][1], "palpite:7:sobe")
    checar("nao faco ideia tambem e opcao",
           any(dado.endswith(":nao_sei") for _, dado in tres))

    montado = json.loads(conversa.teclado(tres))["inline_keyboard"]
    checar("um botao por linha", [len(linha) for linha in montado], [1, 1, 1])
    checar("o rotulo vai legivel", montado[0][0]["text"], "vai subir")

    try:
        conversa.teclado([("x", "d" * (conversa.LIMITE_DADO + 1))])
        checar("dado grande demais e recusado", False)
    except ValueError:
        checar("dado grande demais e recusado", True)

    checar("le de volta o que montou",
           botoes.ler_palpite("palpite:7:cai"), (7, "cai"))
    checar("botao de outra coisa nao vira palpite",
           botoes.ler_palpite("aula:3:proxima"), None)
    checar("escolha inventada e recusada na leitura",
           botoes.ler_palpite("palpite:7:talvez"), None)
    checar("id que nao e numero nao quebra",
           botoes.ler_palpite("palpite:x:cai"), None)


def testar_leitura_das_atualizacoes() -> None:
    titulo("leitura do getUpdates")
    brutas = [
        clique_bruto(10, "palpite:1:sobe"),
        frase_bruta(11, "/ajuda"),
        {"update_id": 12, "message": {"chat": {"id": 1}, "sticker": {}}},  # figurinha
    ]
    with TelegramFalso(brutas) as falso:
        eventos, ultimo = conversa.ouvir(TOKEN, desde=None, espera=3)

    checar("figurinha e ignorada", len(eventos), 2)
    checar("clique virou Clique", isinstance(eventos[0], conversa.Clique))
    checar("frase virou Frase", isinstance(eventos[1], conversa.Frase))
    checar("o dado do botao veio inteiro", eventos[0].dado, "palpite:1:sobe")
    checar("guardou o id da mensagem, para apagar os botoes depois",
           eventos[0].mensagem_id, 42)
    checar("o offset conta ate o update ignorado", ultimo, 12)

    parametros = falso.parametros("getUpdates")
    checar("sem historico, nao manda offset", "offset" not in parametros)
    checar("pede long polling", parametros.get("timeout"), 3)

    with TelegramFalso([]) as falso:
        conversa.ouvir(TOKEN, desde=12, espera=3)
    checar("offset e o ultimo visto + 1",
           falso.parametros("getUpdates").get("offset"), 13)


def testar_conflito() -> None:
    titulo("dois escutadores com o mesmo token")
    erro = telegram_rastreador.ErroTelegram(
        "getUpdates: Conflict: terminated by other getUpdates request"
    )
    with TelegramFalso(erro=erro):
        try:
            conversa.ouvir(TOKEN, desde=None, espera=1)
            checar("conflito vira erro proprio", False)
        except conversa.ConflitoDeEscuta as pego:
            checar("conflito vira erro proprio", True)
            checar("a mensagem diz o que fazer", "professor.bat" in str(pego))

    outro = telegram_rastreador.ErroTelegram("getUpdates: Unauthorized")
    with TelegramFalso(erro=outro):
        try:
            conversa.ouvir(TOKEN, desde=None, espera=1)
            checar("token errado nao vira conflito", False)
        except conversa.ConflitoDeEscuta:
            checar("token errado nao vira conflito", False)
        except telegram_rastreador.ErroTelegram:
            checar("token errado nao vira conflito", True)


def testar_palpite() -> None:
    titulo("palpite vale so uma vez")
    conexao = preparar_banco()
    try:
        alerta_id = banco_rastreador.registrar(
            conexao, ativo="TRX/USDT", direcao="BAIXA", preco=0.33,
            momento=utc(2026, 8, 10, 9),
        )
        palpite_id = banco.abrir(conexao, alerta_id, momento=utc(2026, 8, 10, 9))

        checar("primeira resposta e gravada",
               banco.responder(conexao, palpite_id, "sobe"), banco.GRAVADO)
        checar("a segunda nao troca",
               banco.responder(conexao, palpite_id, "cai"), banco.JA_RESPONDIDO)
        checar("o palpite guardado continua o primeiro",
               banco.ler(conexao, palpite_id)["palpite"], "sobe")

        checar("palpite inventado e recusado",
               banco.responder(conexao, palpite_id, "talvez"), banco.INVALIDO)
        checar("pergunta que nao existe nao quebra",
               banco.responder(conexao, 9999, "sobe"), banco.INEXISTENTE)

        checar("um alerta, uma pergunta so",
               banco.abrir(conexao, alerta_id), palpite_id)

        primeira = banco.abrir(conexao, alerta_id=None)
        segunda = banco.abrir(conexao, alerta_id=None)
        checar("perguntas de teste nao colidem entre si", primeira != segunda)

        checar("contador conta pergunta sem resposta",
               banco.contar(conexao), {"perguntas": 3, "respondidos": 1})
    finally:
        conexao.close()


def testar_rodada_completa() -> None:
    titulo("uma rodada de escuta, do clique ao banco")
    conexao = preparar_banco()
    try:
        palpite_id = banco.abrir(conexao, alerta_id=None)

        with TelegramFalso([clique_bruto(30, f"palpite:{palpite_id}:cai")]) as falso:
            eventos = escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)

        checar("tratou um evento", eventos, 1)
        checar("gravou o palpite", banco.ler(conexao, palpite_id)["palpite"], "cai")
        checar("confirmou o clique", "answerCallbackQuery" in falso.metodos())
        checar("apagou os botoes da mensagem",
               "editMessageReplyMarkup" in falso.metodos())
        checar("o offset ficou guardado", banco.ultimo_update(conexao), 30)

        # reclique da mesma mensagem, ja respondida
        with TelegramFalso([clique_bruto(31, f"palpite:{palpite_id}:sobe")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("reclique nao troca o palpite",
               banco.ler(conexao, palpite_id)["palpite"], "cai")
        checar("reclique nao apaga botao de novo",
               "editMessageReplyMarkup" not in falso.metodos())
        checar("reclique avisa na tela",
               "já respondeu" in falso.parametros("answerCallbackQuery").get("text", ""))

        with TelegramFalso([clique_bruto(32, "lixo")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("botao desconhecido nao derruba a rodada",
               "answerCallbackQuery" in falso.metodos())
        checar("e o offset anda mesmo assim", banco.ultimo_update(conexao), 32)

        with TelegramFalso([frase_bruta(33, "/ajuda")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("/ajuda responde",
               "professor" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(34, "bom dia")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("frase solta nao vira palpite",
               "/ajuda" in falso.parametros("sendMessage").get("text", ""))
    finally:
        conexao.close()


def gravar_sinal(conexao, ativo, momento, origem="sinal", direcao="BAIXA"):
    return banco_rastreador.registrar(
        conexao, ativo=ativo, direcao=direcao, preco=0.3308, origem=origem,
        score=-0.28, forca="fraco", regra_principal="rsi", momento=momento,
        detalhes={"motivos": ["RSI 70 - sobrecomprado"]},
    )


def testar_hora_do_quiz() -> None:
    titulo("hora do quiz (09:00 de Sao Paulo, uma vez por dia)")
    for rotulo, agora, esperado in [
        ("as 14:00, o alvo e hoje de manha", utc(2026, 8, 10, 14), utc(2026, 8, 10, 9)),
        ("as 09:00 em ponto, e hoje", utc(2026, 8, 10, 9), utc(2026, 8, 10, 9)),
        ("as 07:00, ainda vale o de ontem", utc(2026, 8, 11, 7), utc(2026, 8, 10, 9)),
    ]:
        checar(rotulo, quiz.horario_alvo(CONFIG, agora), esperado)

    conexao = preparar_banco()
    try:
        checar("primeira execucao pergunta de imediato",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 10, 14)), True)

        quiz.marcar_perguntado(conexao, CONFIG, utc(2026, 8, 10, 14))
        checar("nao repete na volta seguinte",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 10, 14, 1)), False)
        checar("nao repete a tarde inteira",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 10, 22)), False)
        checar("no dia seguinte antes das 09:00 ainda nao",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 11, 8)), False)
        checar("no dia seguinte depois das 09:00, pergunta",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 11, 10)), True)
        checar("PC so ligado dois dias depois: pergunta assim mesmo",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 13, 15)), True)
        checar("nao acorda ninguem as 03:00",
               quiz.deve_perguntar(conexao, CONFIG, utc(2026, 8, 12, 3)), False)

        desligado = {**CONFIG, "professor": {"ativo": False, "quiz": {"ativo": True}}}
        checar("desligado no config nao pergunta",
               quiz.deve_perguntar(conexao, desligado, utc(2026, 8, 12, 14)), False)
    finally:
        conexao.close()


def testar_escolha_do_alerta() -> None:
    titulo("sobre qual alerta perguntar")
    conexao = preparar_banco()
    agora = utc(2026, 8, 10, 14)
    try:
        checar("banco vazio nao rende pergunta",
               quiz.escolher_alerta(conexao, CONFIG, agora), None)

        gravar_sinal(conexao, "VELHO/USDT", agora - timedelta(hours=30))
        checar("alerta de ontem nao serve: o preco ja andou",
               quiz.escolher_alerta(conexao, CONFIG, agora), None)

        gravar_sinal(conexao, "MOEDANOVA", agora - timedelta(hours=1),
                     origem="descoberta", direcao="ALTA")
        checar("moeda nova nao vira quiz",
               quiz.escolher_alerta(conexao, CONFIG, agora), None)

        antigo = gravar_sinal(conexao, "ETH/USDT", agora - timedelta(hours=5))
        recente = gravar_sinal(conexao, "TRX/USDT", agora - timedelta(hours=2))
        escolhido = quiz.escolher_alerta(conexao, CONFIG, agora)
        checar("pega o sinal mais recente", escolhido.id, recente)

        banco.abrir(conexao, alerta_id=recente, momento=agora)
        segundo = quiz.escolher_alerta(conexao, CONFIG, agora)
        checar("nao pergunta duas vezes sobre o mesmo alerta", segundo.id, antigo)
    finally:
        conexao.close()


def testar_texto_da_pergunta() -> None:
    titulo("texto da pergunta")
    alerta = banco_rastreador.AlertaGravado(
        id=15, momento=utc(2026, 8, 10, 9), ativo="TRX/USDT", origem="sinal",
        direcao="BAIXA", score=-0.28, preco=0.3308, regra_principal="rsi",
        forca="fraco", detalhes={"motivos": ["RSI 70 - sobrecomprado"]},
    )
    texto = quiz.texto(alerta, CONFIG, SAO_PAULO)
    checar("mostra o ativo", "TRX/USDT" in texto)
    checar("mostra o preco do momento", "0.3308" in texto)
    checar("diz a janela", "24 horas" in texto)
    checar("pergunta antes de explicar", "mais alto ou mais baixo" in texto)
    checar("hora local antes da UTC", "10/08 09:00  //  10/08 12:00 UTC" in texto)
    checar("mostra a aposta do programa", "BAIXA" in texto)
    checar("nao entrega resultado nenhum", "acert" not in texto.lower())

    sem_ancora = {**CONFIG, "professor": {
        "ativo": True,
        "quiz": {**CONFIG["professor"]["quiz"], "mostrar_aposta_do_programa": False},
    }}
    seco = quiz.texto(alerta, sem_ancora, SAO_PAULO)
    checar("desligado, nao revela o lado do programa", "BAIXA" not in seco)
    checar("desligado, nao revela o motivo", "RSI" not in seco)
    checar("mas continua perguntando", "mais alto ou mais baixo" in seco)


def testar_envio_do_quiz() -> None:
    titulo("envio do quiz do dia")
    conexao = preparar_banco()
    agora = utc(2026, 8, 10, 14)
    try:
        with TelegramFalso() as falso:
            vazio = quiz.perguntar(conexao, TOKEN, "123", CONFIG, agora)
        checar("sem alerta, nao inventa pergunta", vazio, None)
        checar("e nao manda nada", falso.metodos(), [])

        alerta_id = gravar_sinal(conexao, "TRX/USDT", agora - timedelta(hours=2))
        with TelegramFalso() as falso:
            palpite_id = quiz.perguntar(conexao, TOKEN, "123", CONFIG, agora)

        checar("abriu a pergunta", palpite_id is not None)
        parametros = falso.parametros("sendMessage")
        checar("mandou com botoes", "reply_markup" in parametros)
        checar("o botao aponta para a pergunta certa",
               f"palpite:{palpite_id}:sobe" in parametros["reply_markup"])

        linha = banco.ler(conexao, palpite_id)
        checar("a pergunta ficou ligada ao alerta", linha["alerta_id"], alerta_id)
        checar("guardou o id da mensagem", linha["mensagem_id"], 555)
        checar("a janela veio do config", linha["janela_horas"], 24)
        checar("nasce sem resposta", linha["palpite"], None)

        with TelegramFalso() as falso:
            repetida = quiz.perguntar(conexao, TOKEN, "123", CONFIG, agora)
        checar("nao repete o mesmo alerta na pergunta seguinte", repetida, None)
    finally:
        conexao.close()


def testar_comando_quiz() -> None:
    titulo("/quiz sob demanda")
    conexao = preparar_banco()
    try:
        with TelegramFalso([frase_bruta(40, "/quiz")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("sem alerta, explica em vez de calar",
               "não tenho alerta" in falso.parametros("sendMessage").get("text", "").lower())

        gravar_sinal(conexao, "TRX/USDT", banco._agora() - timedelta(hours=1))
        with TelegramFalso([frase_bruta(41, "/quiz")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("com alerta, manda a pergunta com botoes",
               "reply_markup" in falso.parametros("sendMessage"))
        checar("sob demanda nao gasta a pergunta do dia",
               banco_rastreador.ler_estado(conexao, quiz.CHAVE_ULTIMO_QUIZ), None)
    finally:
        conexao.close()


def main() -> int:
    preparar_saida()
    testar_teclado()
    testar_leitura_das_atualizacoes()
    testar_conflito()
    testar_palpite()
    testar_rodada_completa()
    testar_hora_do_quiz()
    testar_escolha_do_alerta()
    testar_texto_da_pergunta()
    testar_envio_do_quiz()
    testar_comando_quiz()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
