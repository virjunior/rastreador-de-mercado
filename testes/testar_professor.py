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

from professor import banco, botoes, devolutiva, escuta, quiz  # noqa: E402
from professor import telegram as conversa  # noqa: E402
from rastreador.alertas import telegram as telegram_rastreador  # noqa: E402
from rastreador.historico import banco as banco_rastreador  # noqa: E402
from rastreador.historico import conferencia  # noqa: E402
from testes.ajuda import (  # noqa: E402
    SAO_PAULO, banco_em_memoria, checar, preparar_saida, resultado, titulo, utc,
)

TOKEN = "token-de-mentira"

CONFIG = {
    "geral": {"fuso_horario": "America/Sao_Paulo"},
    "alertas": {
        "silencio_noturno": {"ativo": True, "inicio": "23:00", "fim": "07:00"},
    },
    "historico": {"faixa_neutra_pct": {1: 0.4, 24: 2.0, 168: 6.0}},
    "professor": {
        "ativo": True,
        "quiz": {
            "ativo": True, "hora": "09:00", "janela_horas": 24,
            "idade_maxima_horas": 12, "mostrar_aposta_do_programa": True,
        },
        "devolutiva": {"ativo": True, "maximo_por_rodada": 5},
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


def preparar_devolutiva(conexao, palpite, variacao_pct, direcao="BAIXA", janela=24):
    """Um ciclo inteiro ja vivido: alerta, pergunta, resposta e conferencia."""
    momento = utc(2026, 8, 10, 9)
    alerta_id = gravar_sinal(conexao, "TRX/USDT", momento, direcao=direcao)
    palpite_id = banco.abrir(conexao, alerta_id, momento=momento, janela_horas=janela)
    banco.responder(conexao, palpite_id, palpite, momento=momento)
    banco_rastreador.gravar_checagem(
        conexao, alerta_id, janela,
        preco=0.3308 * (1 + variacao_pct / 100),
        variacao_pct=variacao_pct,
        veredito=conferencia.julgar(direcao, variacao_pct, 2.0),
    )
    return palpite_id


def testar_julgamento_do_aluno() -> None:
    titulo("julgar o palpite do aluno com a mesma regua do programa")
    for rotulo, palpite, variacao, esperado in [
        ("disse que sobe e subiu", "sobe", 3.0, banco_rastreador.ACERTO),
        ("disse que sobe e caiu", "sobe", -3.0, banco_rastreador.ERRO),
        ("disse que cai e caiu", "cai", -3.0, banco_rastreador.ACERTO),
        ("disse que cai e subiu", "cai", 3.0, banco_rastreador.ERRO),
        ("acertou o lado mas mal andou", "sobe", 0.5, banco_rastreador.NEUTRO),
        ("errou o lado e mal andou", "cai", 0.5, banco_rastreador.NEUTRO),
        ("passou a vez", "nao_sei", 3.0, devolutiva.PASSOU),
        ("passou a vez, mercado parado", "nao_sei", 0.1, devolutiva.PASSOU),
    ]:
        checar(rotulo, devolutiva.julgar_aluno(palpite, variacao, 2.0), esperado)


def testar_texto_da_devolutiva() -> None:
    titulo("texto do resultado")
    conexao = preparar_banco()
    try:
        # aluno disse que sobe, subiu 8%: aluno acertou, programa (BAIXA) errou
        preparar_devolutiva(conexao, "sobe", 8.0)
        linha = banco.pendentes_de_resultado(conexao)[0]
        texto = devolutiva.texto(linha, CONFIG, SAO_PAULO)

        checar("mostra o ativo", "TRX/USDT" in texto)
        checar("mostra a variacao", "+8.00%" in texto)
        checar("mostra o que o aluno disse", "vai subir" in texto)
        checar("marca o acerto do aluno", devolutiva.CERTO in texto)
        checar("marca o erro do programa", devolutiva.ERRADO in texto)
        checar("diz que o aluno leu melhor", "melhor que o programa" in texto)
        checar("repete o motivo do alerta", "RSI 70" in texto)
        checar("aponta o alerta de origem", "#" in texto)
        checar("movimento de 8% nao dispara aviso de taxa",
               "taxa de corretora" not in texto)
    finally:
        conexao.close()


def testar_casos_chatos_da_devolutiva() -> None:
    titulo("neutro, passou e o aviso da taxa")

    conexao = preparar_banco()
    try:
        preparar_devolutiva(conexao, "sobe", 0.5)
        texto = devolutiva.texto(banco.pendentes_de_resultado(conexao)[0],
                                 CONFIG, SAO_PAULO)
        checar("neutro explica a faixa", "faixa neutra" in texto.lower())
        checar("neutro nao acusa ninguem de errar",
               "Ninguém acertou" not in texto)
        checar("neutro cita o tamanho da faixa", "2.0%" in texto)
    finally:
        conexao.close()

    conexao = preparar_banco()
    try:
        preparar_devolutiva(conexao, "nao_sei", 3.0)
        texto = devolutiva.texto(banco.pendentes_de_resultado(conexao)[0],
                                 CONFIG, SAO_PAULO)
        checar("passar nao e tratado como erro", "melhor que chutar" in texto)
        checar("mas conta o que aconteceu", "subiu 3.00%" in texto)
    finally:
        conexao.close()

    conexao = preparar_banco()
    try:
        # Acerto raspando a faixa neutra: 2,5% em 24h. A taxa come 4% disso.
        # Com o limite antigo (movimento abaixo de 1%) este aviso nunca sairia
        # em 24h, porque abaixo de 2% ja e neutro - era codigo morto.
        preparar_devolutiva(conexao, "cai", -2.5, direcao="BAIXA")
        texto = devolutiva.texto(banco.pendentes_de_resultado(conexao)[0],
                                 CONFIG, SAO_PAULO)
        checar("acerto apertado lembra da taxa", "taxa de corretora" in texto)
        checar("diz quanto a taxa comeria", "4% de um resultado" in texto)
        checar("e da a licao central do projeto",
               "ganhar dinheiro são coisas diferentes" in texto)
        # Quem so compra nao ganha com queda. Chamar isso de "seu ganho"
        # ensinaria errado justo quem esta comecando.
        checar("acerto de BAIXA avisa que queda nao vira lucro sozinha",
               "não vira lucro sozinho" in texto)
        checar("e diz para que serve", "serve para" in texto)
    finally:
        conexao.close()

    conexao = preparar_banco()
    try:
        preparar_devolutiva(conexao, "sobe", 8.0, direcao="ALTA")
        texto = devolutiva.texto(banco.pendentes_de_resultado(conexao)[0],
                                 CONFIG, SAO_PAULO)
        checar("acerto de ALTA nao recebe a ressalva da venda",
               "não vira lucro sozinho" not in texto)
    finally:
        conexao.close()


def testar_fila_da_devolutiva() -> None:
    titulo("fila dos resultados")
    conexao = preparar_banco()
    agora = utc(2026, 8, 11, 14)
    try:
        with TelegramFalso() as falso:
            checar("nada a devolver nao manda nada",
                   devolutiva.entregar_pendentes(conexao, TOKEN, "123", CONFIG, agora), 0)
            checar("e nao fala com o Telegram", falso.metodos(), [])

        palpite_id = preparar_devolutiva(conexao, "sobe", 3.0)

        with TelegramFalso() as falso:
            noite = devolutiva.entregar_pendentes(
                conexao, TOKEN, "123", CONFIG, utc(2026, 8, 11, 3)
            )
        checar("silencio noturno segura", noite, 0)
        checar("silencio nao consome a fila",
               len(banco.pendentes_de_resultado(conexao)), 1)

        with TelegramFalso() as falso:
            enviados = devolutiva.entregar_pendentes(conexao, TOKEN, "123", CONFIG, agora)
        checar("entregou", enviados, 1)
        checar("saiu do banco marcado",
               banco.ler(conexao, palpite_id)["resultado_enviado"], 1)
        checar("nao repete na volta seguinte",
               devolutiva.entregar_pendentes(conexao, TOKEN, "123", CONFIG, agora), 0)

        desligado = {**CONFIG, "professor": {**CONFIG["professor"], "ativo": False}}
        preparar_devolutiva(conexao, "cai", -3.0)
        with TelegramFalso():
            checar("desligado no config nao entrega",
                   devolutiva.entregar_pendentes(conexao, TOKEN, "123", desligado, agora), 0)
    finally:
        conexao.close()


def testar_quem_fica_de_fora() -> None:
    titulo("quem nao entra na fila de resultado")
    conexao = preparar_banco()
    momento = utc(2026, 8, 10, 9)
    try:
        # pergunta de teste, sem alerta: nunca tera checagem
        banco.responder(conexao, banco.abrir(conexao, alerta_id=None), "sobe")

        # pergunta sem resposta
        sem_resposta = gravar_sinal(conexao, "ETH/USDT", momento)
        banco.abrir(conexao, sem_resposta, momento=momento)
        banco_rastreador.gravar_checagem(conexao, sem_resposta, 24, 1.0, 3.0, "acerto")

        # respondida, mas a janela ainda nao foi conferida
        sem_checagem = gravar_sinal(conexao, "SOL/USDT", momento)
        banco.responder(conexao, banco.abrir(conexao, sem_checagem, momento=momento),
                        "cai")

        checar("nenhuma das tres entra na fila",
               len(banco.pendentes_de_resultado(conexao)), 0)

        # a checagem de outra janela tambem nao serve
        banco_rastreador.gravar_checagem(conexao, sem_checagem, 1, 1.0, 3.0, "acerto")
        checar("checagem de 1h nao responde palpite de 24h",
               len(banco.pendentes_de_resultado(conexao)), 0)

        banco_rastreador.gravar_checagem(conexao, sem_checagem, 24, 1.0, 3.0, "acerto")
        checar("com a checagem certa, entra",
               len(banco.pendentes_de_resultado(conexao)), 1)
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
    testar_julgamento_do_aluno()
    testar_texto_da_devolutiva()
    testar_casos_chatos_da_devolutiva()
    testar_fila_da_devolutiva()
    testar_quem_fica_de_fora()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
