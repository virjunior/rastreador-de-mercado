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

from professor import (  # noqa: E402
    banco, botoes, carteira, curriculo, devolutiva, escuta, placar, precos, quiz,
)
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
            "idade_maxima_horas": 12, "quando_mostrar_aposta": "depois",
        },
        "devolutiva": {"ativo": True, "maximo_por_rodada": 5},
        "placar": {"ativo": True, "dias": 7},
        "carteira": {
            "ativo": True, "saldo_inicial": 1000.0, "taxa_pct": 0.05,
            "moeda_base": "USDT", "simbolo_moeda": "$",
        },
    },
}


class SegredosFalsos:
    token = TOKEN
    chat_id = "123456789"
    pronto = True


def com_quiz(mudancas: dict) -> dict:
    """CONFIG com a secao do quiz alterada, sem tocar no original."""
    return {**CONFIG, "professor": {
        **CONFIG["professor"],
        "quiz": {**CONFIG["professor"]["quiz"], **mudancas},
    }}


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
    checar("nao entrega resultado nenhum", "acert" not in texto.lower())

    # No padrao (depois), a pergunta sai seca: nada de ancora
    checar("padrao nao revela o lado do programa", "BAIXA" not in texto)
    checar("padrao nao revela o motivo", "RSI" not in texto)

    revelacao = quiz.aposta(alerta, CONFIG)
    checar("a aposta vem numa mensagem propria", "BAIXA" in revelacao)
    checar("com o motivo junto", "RSI 70" in revelacao)
    checar("e com a ressalva do 50%", "50%" in revelacao)
    checar("sem entregar resultado", "acertou" not in revelacao.lower())

    junto = com_quiz({"quando_mostrar_aposta": "junto"})
    tudo = quiz.texto(alerta, junto, SAO_PAULO)
    checar("junto: a aposta volta para a pergunta", "BAIXA" in tudo)
    checar("junto: nao manda mensagem separada", quiz.aposta(alerta, junto), None)

    nunca = com_quiz({"quando_mostrar_aposta": "nunca"})
    checar("nunca: some da pergunta", "BAIXA" not in quiz.texto(alerta, nunca, SAO_PAULO))
    checar("nunca: e nao vira mensagem depois", quiz.aposta(alerta, nunca), None)

    bobagem = com_quiz({"quando_mostrar_aposta": "talvez"})
    checar("valor invalido no config cai no padrao",
           quiz.quando_mostrar_aposta(bobagem), quiz.DEPOIS)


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


def testar_revelacao_depois_do_clique() -> None:
    titulo("a aposta do programa chega depois do palpite, nunca antes")
    conexao = preparar_banco()
    momento = utc(2026, 8, 10, 9)
    try:
        alerta_id = gravar_sinal(conexao, "TRX/USDT", momento)
        palpite_id = banco.abrir(conexao, alerta_id, momento=momento)

        with TelegramFalso([clique_bruto(50, f"palpite:{palpite_id}:sobe")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)

        checar("o palpite foi gravado antes de qualquer revelacao",
               banco.ler(conexao, palpite_id)["palpite"], "sobe")
        enviado = falso.parametros("sendMessage").get("text", "")
        checar("revelou o lado do programa", "BAIXA" in enviado)
        checar("com o motivo", "RSI 70" in enviado)
        checar("a revelacao vem depois de confirmar o clique",
               falso.metodos().index("answerCallbackQuery")
               < falso.metodos().index("sendMessage"))

        # reclique: o palpite ja existe, nao ha nada novo para revelar
        with TelegramFalso([clique_bruto(51, f"palpite:{palpite_id}:cai")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("reclique nao revela de novo", "sendMessage" not in falso.metodos())

        # pergunta de teste nao tem alerta por tras: nada a revelar
        solta = banco.abrir(conexao, alerta_id=None)
        with TelegramFalso([clique_bruto(52, f"palpite:{solta}:sobe")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("pergunta sem alerta nao quebra a revelacao",
               banco.ler(conexao, solta)["palpite"], "sobe")
        checar("e nao inventa mensagem", "sendMessage" not in falso.metodos())

        nunca = com_quiz({"quando_mostrar_aposta": "nunca"})
        outro = banco.abrir(conexao, gravar_sinal(conexao, "ETH/USDT", momento),
                            momento=momento)
        with TelegramFalso([clique_bruto(53, f"palpite:{outro}:cai")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), nunca, espera=1)
        checar("com 'nunca', o clique nao revela nada",
               "sendMessage" not in falso.metodos())
        checar("mas o palpite continua sendo gravado",
               banco.ler(conexao, outro)["palpite"], "cai")
    finally:
        conexao.close()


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


def caso(conexao, ativo, palpite, variacao_pct, direcao, momento=None, janela=24):
    """Um palpite ja respondido e ja conferido, para alimentar o placar."""
    momento = momento or utc(2026, 8, 10, 9)
    alerta_id = gravar_sinal(conexao, ativo, momento, direcao=direcao)
    palpite_id = banco.abrir(conexao, alerta_id, momento=momento, janela_horas=janela)
    banco.responder(conexao, palpite_id, palpite, momento=momento)
    banco_rastreador.gravar_checagem(
        conexao, alerta_id, janela, 1.0, variacao_pct,
        conferencia.julgar(direcao, variacao_pct, 2.0),
    )


def testar_apuracao_do_placar() -> None:
    titulo("apuracao do placar do aluno")
    conexao = preparar_banco()
    try:
        vazio = placar.apurar(conexao, CONFIG)
        checar("sem palpite, nada apurado", vazio.respondidos, 0)
        checar("e sem base de mercado", vazio.base_do_mercado, None)
        checar("nem margem", vazio.margem_pp, None)

        # 5 casos: aluno acerta 3 dos 4 conclusivos; 1 e neutro
        caso(conexao, "A/USDT", "sobe", +5.0, "ALTA")     # aluno ok, programa ok
        caso(conexao, "B/USDT", "sobe", +5.0, "BAIXA")    # aluno ok, programa erra
        caso(conexao, "C/USDT", "cai", -5.0, "ALTA")      # aluno ok, programa erra
        caso(conexao, "D/USDT", "cai", +5.0, "ALTA")      # aluno erra, programa ok
        caso(conexao, "E/USDT", "sobe", +0.5, "ALTA")     # ninguem: parado

        apuracao = placar.apurar(conexao, CONFIG)
        checar("contou todos os respondidos", apuracao.respondidos, 5)
        checar("aluno: 3 acertos", apuracao.aluno.acertos, 3)
        checar("aluno: 1 erro", apuracao.aluno.erros, 1)
        checar("aluno: 1 neutro fora da conta", apuracao.aluno.neutros, 1)
        checar("aluno: 75%", round(apuracao.aluno.taxa), 75)
        checar("programa: 50%", round(apuracao.programa.taxa), 50)

        # 4 conclusivos, 3 subiram
        checar("base do mercado sai das mesmas janelas",
               round(apuracao.base_do_mercado), 75)
        checar("margem grande com 4 casos", round(apuracao.margem_pp), 49)

        caso(conexao, "F/USDT", "nao_sei", +5.0, "ALTA")
        com_passe = placar.apurar(conexao, CONFIG)
        checar("passar e contado a parte", com_passe.aluno.passou, 1)
        checar("e nao mexe na taxa do aluno",
               round(com_passe.aluno.taxa), 75)
    finally:
        conexao.close()

    # Empatar com a base do mercado nao e acertar nada: bastava dizer "sobe"
    conexao = preparar_banco()
    try:
        for i in range(3):
            caso(conexao, "S/USDT" + str(i), "sobe", +5.0, "ALTA")
        caso(conexao, "Q/USDT", "sobe", -5.0, "ALTA")

        empate = placar.apurar(conexao, CONFIG)
        checar("aluno acertou 75%", round(empate.aluno.taxa), 75)
        checar("mas o mercado subiu 75% das vezes",
               round(empate.base_do_mercado), 75)
        checar("logo, a vantagem e zero", round(empate.vantagem(empate.aluno)), 0)
        checar("e o texto diz isso, em vez de so mostrar 75%",
               "+0.0 pontos" in placar.texto(conexao, CONFIG))
    finally:
        conexao.close()


def testar_texto_do_placar() -> None:
    titulo("texto do placar")
    conexao = preparar_banco()
    try:
        vazio = placar.texto(conexao, CONFIG)
        checar("placar vazio explica a espera", "conferencia de 24h" in vazio)
        checar("e nao inventa porcentagem", "%" not in vazio)

        for i in range(4):
            caso(conexao, f"X{i}/USDT", "sobe", +5.0, "ALTA")
        caso(conexao, "Y/USDT", "cai", +5.0, "ALTA")

        texto = placar.texto(conexao, CONFIG)
        checar("mostra as tres linhas",
               all(nome in texto for nome in ("Voce", "Programa", "Mercado")))
        checar("explica o que e a linha do mercado",
               "quem respondesse 'sobe'" in texto)
        checar("diz que 50% nao e a referencia", "nao os 50% da moeda" in texto)
        checar("mostra a margem", "mais ou menos" in texto)
        checar("diz a vantagem em pontos, nao so a taxa crua",
               "vantagem sobre o mercado" in texto)
        checar("e a do programa tambem", "A do programa" in texto)
        checar("avisa que ainda nao significa nada",
               "nada aqui significa" in texto)
        checar("diz de quantas precisa",
               str(placar.MINIMO_PARA_SIGNIFICAR) in texto)
    finally:
        conexao.close()


def testar_placar_semanal() -> None:
    titulo("envio semanal do placar do aluno")
    conexao = preparar_banco()
    try:
        semanal = {**CONFIG, "historico": {
            **CONFIG["historico"],
            "relatorio_semanal": {"ativo": True, "dia": "domingo", "hora": "18:00"},
        }}
        domingo_tarde = utc(2026, 8, 9, 19)

        checar("primeira vez envia",
               placar.deve_enviar(conexao, semanal, domingo_tarde), True)
        placar.marcar_enviado(conexao, semanal, domingo_tarde)
        checar("nao repete na volta seguinte",
               placar.deve_enviar(conexao, semanal, utc(2026, 8, 9, 19, 5)), False)
        checar("nao repete no meio da semana",
               placar.deve_enviar(conexao, semanal, utc(2026, 8, 12, 14)), False)
        checar("no domingo seguinte, envia",
               placar.deve_enviar(conexao, semanal, utc(2026, 8, 16, 19)), True)

        desligado = {**semanal, "professor": {**CONFIG["professor"],
                                              "placar": {"ativo": False}}}
        checar("desligado no config nao envia",
               placar.deve_enviar(conexao, desligado, utc(2026, 8, 16, 19)), False)

        # a marca do professor nao pode ser a mesma do rastreador
        checar("marca propria, separada da do rastreador",
               banco_rastreador.ler_estado(conexao, "ultimo_placar_semanal"), None)
    finally:
        conexao.close()


def testar_comando_placar() -> None:
    titulo("/placar sob demanda")
    conexao = preparar_banco()
    try:
        caso(conexao, "A/USDT", "sobe", +5.0, "ALTA")
        with TelegramFalso([frase_bruta(60, "/placar")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        enviado = falso.parametros("sendMessage").get("text", "")
        checar("responde ao comando", "SEU PLACAR" in enviado)
        checar("vai dentro de <pre> para nao desmontar",
               enviado.startswith("<pre>"))
    finally:
        conexao.close()


def testar_curriculo() -> None:
    titulo("as cinco aulas")
    conexao = preparar_banco()
    try:
        checar("comeca no nivel 1", curriculo.nivel(conexao), 1)
        checar("sao cinco", curriculo.TOTAL, 5)
        checar("nenhuma aula vazia",
               all(len(a.corpo) > 400 for a in curriculo.AULAS))

        texto = curriculo.texto(conexao, 1)
        checar("aula 1 se identifica", "Aula 1 de 5" in texto)
        checar("aula 1 traz os numeros medidos aqui", "0,4%" in texto)
        checar("aula 2 conta que a EMA foi desligada",
               "desligada" in curriculo.texto(conexao, 2))
        checar("aula 3 explica o MACD invertido",
               "ao contrário" in curriculo.texto(conexao, 3))
        checar("aula 4 mostra o movimento medio negativo",
               "−0,008%" in curriculo.texto(conexao, 4))
        checar("aula 5 fecha com a licao central",
               "expectativa negativa" in curriculo.texto(conexao, 5))
        checar("aula que nao existe devolve None",
               curriculo.texto(conexao, 9), None)

        checar("sem alerta recente a aula sai sem exemplo",
               "No seu caso" not in texto)
        gravar_sinal(conexao, "TRX/USDT", banco._agora() - timedelta(hours=2))
        checar("com alerta recente, a aula ancora no caso real",
               "No seu caso" in curriculo.texto(conexao, 1))

        for esperado in (2, 3, 4, 5):
            checar(f"avanca para {esperado}", curriculo.avancar(conexao), esperado)
        checar("nao passa da ultima", curriculo.avancar(conexao), 5)
        checar("e sabe que terminou", curriculo.concluiu(conexao), True)

        indice = curriculo.indice(conexao)
        checar("indice lista as cinco", indice.count("<b>"), 7)  # titulo + 5 + /aula
        checar("indice marca as concluidas", "✅" in indice)
    finally:
        conexao.close()


def testar_avanco_pelo_botao() -> None:
    titulo("botao de fim de aula")
    conexao = preparar_banco()
    try:
        with TelegramFalso([frase_bruta(70, "/aula")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        parametros = falso.parametros("sendMessage")
        checar("/aula manda a aula 1", "Aula 1 de 5" in parametros.get("text", ""))
        checar("com o botao de avancar", "reply_markup" in parametros)
        checar("o botao leva o numero da aula lida",
               "aula:1:proxima" in parametros["reply_markup"])

        with TelegramFalso([clique_bruto(71, "aula:1:proxima")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("o clique destrava a 2", curriculo.nivel(conexao), 2)
        checar("e ja manda a aula seguinte",
               "Aula 2 de 5" in falso.parametros("sendMessage").get("text", ""))

        # reapertar o botao da aula 1 nao pode empurrar de novo
        with TelegramFalso([clique_bruto(72, "aula:1:proxima")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("botao de aula ja fechada nao avanca", curriculo.nivel(conexao), 2)
        checar("e avisa", "já tinha fechado"
               in falso.parametros("answerCallbackQuery").get("text", ""))

        for numero in (2, 3, 4):
            with TelegramFalso([clique_bruto(80 + numero, f"aula:{numero}:proxima")]):
                escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("chegou na ultima", curriculo.nivel(conexao), 5)

        with TelegramFalso([frase_bruta(90, "/aula")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("a ultima aula nao tem botao de proxima",
               "reply_markup" not in falso.parametros("sendMessage"))

        with TelegramFalso([clique_bruto(91, "aula:5:proxima")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("fechar a ultima anuncia o fim do curso",
               "terminou as cinco aulas" in falso.parametros("sendMessage").get("text", ""))
    finally:
        conexao.close()


def testar_carteira() -> None:
    titulo("carteira de papel: a taxa e cobrada")
    conexao = preparar_banco()
    try:
        checar("comeca com o saldo do config",
               carteira.saldo(conexao, CONFIG), 1000.0)
        checar("e sem posicao", carteira.abertas(conexao), [])

        posicao = carteira.comprar(conexao, CONFIG, "TRX/USDT", 200.0, 0.50)
        checar("comprou", posicao.valor, 200.0)
        checar("o dinheiro saiu do livre",
               carteira.saldo(conexao, CONFIG), 800.0)

        # +1% de 200 = 2,00 bruto; taxa = 200 * 0,05% * 2 = 0,20
        variacao, liquido = posicao.resultado(0.505)
        checar("variacao bruta", round(variacao, 4), 1.0)
        checar("liquido ja sem as duas pontas da taxa", round(liquido, 4), 1.80)

        # movimento menor que a taxa: acerta a direcao e perde dinheiro
        _, quase = posicao.resultado(0.5005)
        checar("subida de 0,1% vira prejuizo por causa da taxa", quase < 0, True)

        try:
            carteira.comprar(conexao, CONFIG, "TRX/USDT", 100.0, 0.50)
            checar("nao deixa comprar o mesmo duas vezes", False)
        except carteira.ErroDaCarteira:
            checar("nao deixa comprar o mesmo duas vezes", True)

        try:
            carteira.comprar(conexao, CONFIG, "BTC/USDT", 5000.0, 100.0)
            checar("nao deixa gastar o que nao tem", False)
        except carteira.ErroDaCarteira as erro:
            checar("nao deixa gastar o que nao tem", True)
            checar("e diz quanto ha livre", "800" in str(erro))

        try:
            carteira.comprar(conexao, CONFIG, "ETH/USDT", -5.0, 100.0)
            checar("recusa valor negativo", False)
        except carteira.ErroDaCarteira:
            checar("recusa valor negativo", True)

        _, variacao, liquido = carteira.vender(conexao, CONFIG, "TRX/USDT", 0.505)
        checar("vendeu com o mesmo resultado", round(liquido, 4), 1.80)
        checar("a posicao fechou", carteira.abertas(conexao), [])
        checar("o dinheiro voltou com o lucro liquido",
               round(carteira.saldo(conexao, CONFIG), 4), 1001.80)

        try:
            carteira.vender(conexao, CONFIG, "TRX/USDT", 0.50)
            checar("nao vende o que nao tem", False)
        except carteira.ErroDaCarteira:
            checar("nao vende o que nao tem", True)
    finally:
        conexao.close()


def testar_textos_da_carteira() -> None:
    titulo("o que a carteira diz")
    conexao = preparar_banco()
    try:
        posicao = carteira.comprar(conexao, CONFIG, "TRX/USDT", 200.0, 0.50)
        compra = carteira.texto_compra(posicao, CONFIG, carteira.saldo(conexao, CONFIG))
        checar("a compra mostra a taxa cobrada", "0.10" in compra)
        checar("e quanto precisa subir so para empatar", "0.10%" in compra)

        # subiu 0,05%: ganho bruto menor que a taxa
        variacao, liquido = posicao.resultado(0.50025)
        venda = carteira.texto_venda(posicao, variacao, liquido, CONFIG, 0.50025)
        checar("preco subiu e o resultado foi negativo", liquido < 0, True)
        checar("o texto diz isso com todas as letras",
               "preço subiu e você perdeu dinheiro" in venda)
        checar("e liga com o achado do backtest", "backtest" in venda)
        checar("perda nao recebe o aviso de confianca falsa",
               "dinheiro de mentira" not in venda)

        # lucro de verdade: o aviso de confianca falsa aparece
        variacao, liquido = posicao.resultado(0.60)
        ganho = carteira.texto_venda(posicao, variacao, liquido, CONFIG, 0.60)
        checar("lucro recebe o aviso de confianca falsa",
               "dinheiro de mentira" in ganho)

        aberta = carteira.texto_carteira(conexao, CONFIG, {"TRX/USDT": 0.60})
        checar("mostra a posicao aberta", "TRX/USDT" in aberta)
        checar("com o resultado em aberto", "+20.00%" in aberta)
        checar("ganhando, avisa da confianca falsa",
               "dinheiro de mentira" in aberta)

        perdendo = carteira.texto_carteira(conexao, CONFIG, {"TRX/USDT": 0.40})
        checar("perdendo, nao repete o aviso",
               "dinheiro de mentira" not in perdendo)

        sem_cotacao = carteira.texto_carteira(conexao, CONFIG, {})
        checar("sem cotacao, mostra a posicao assim mesmo",
               "sem cotação agora" in sem_cotacao)
    finally:
        conexao.close()

    conexao = preparar_banco()
    try:
        vazia = carteira.texto_carteira(conexao, CONFIG, {})
        checar("carteira vazia ensina o comando", "/comprar 200 TRX" in vazia)
    finally:
        conexao.close()


def testar_comandos_da_carteira() -> None:
    titulo("comandos da carteira")
    conexao = preparar_banco()
    original = precos.agora
    precos.agora = lambda ativo, config: 0.50
    try:
        with TelegramFalso([frase_bruta(100, "/comprar 200 trx")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("minusculo vira o par completo",
               carteira.posicao_de(conexao, "TRX/USDT") is not None)
        checar("confirma a compra",
               "Comprado" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(101, "/comprar")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("sem argumento, ensina o formato",
               "/comprar 200 TRX" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(102, "/comprar muito TRX")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("valor que nao e numero nao quebra",
               "/comprar 200 TRX" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(103, "/vender BTC")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("vender o que nao tem avisa",
               "não tem BTC/USDT" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(104, "/carteira")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("/carteira responde",
               "carteira de papel" in falso.parametros("sendMessage").get("text", ""))

        with TelegramFalso([frase_bruta(105, "/vender TRX")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("vendeu", carteira.posicao_de(conexao, "TRX/USDT"), None)
        checar("confirma a venda",
               "Vendido" in falso.parametros("sendMessage").get("text", ""))
    finally:
        precos.agora = original
        conexao.close()

    # corretora fora do ar: a compra nao pode acontecer pela metade
    conexao = preparar_banco()
    def estoura(ativo, config):
        raise precos.SemPreco(ativo)
    precos.agora = estoura
    try:
        with TelegramFalso([frase_bruta(110, "/comprar 200 TRX")]) as falso:
            escuta.uma_rodada(conexao, SegredosFalsos(), CONFIG, espera=1)
        checar("sem cotacao, nada e comprado", carteira.abertas(conexao), [])
        checar("e o saldo continua intacto",
               carteira.saldo(conexao, CONFIG), 1000.0)
        checar("com o motivo na tela",
               "não foi feita" in falso.parametros("sendMessage").get("text", ""))
    finally:
        precos.agora = original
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
    testar_revelacao_depois_do_clique()
    testar_julgamento_do_aluno()
    testar_texto_da_devolutiva()
    testar_casos_chatos_da_devolutiva()
    testar_fila_da_devolutiva()
    testar_quem_fica_de_fora()
    testar_apuracao_do_placar()
    testar_texto_do_placar()
    testar_placar_semanal()
    testar_comando_placar()
    testar_curriculo()
    testar_avanco_pelo_botao()
    testar_carteira()
    testar_textos_da_carteira()
    testar_comandos_da_carteira()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
