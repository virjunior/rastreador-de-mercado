"""O que fazer com cada clique de botao e cada frase digitada.

Por enquanto o professor entende o botao do quiz e um punhado de comandos. A
devolutiva de 24h, o placar do aluno e as aulas entram por cima disto.
"""

from __future__ import annotations

import logging
import sqlite3

from professor import banco, botoes, carteira, curriculo, placar, precos, quiz
from professor import telegram as conversa
from professor.config import Segredos
from rastreador.alertas import formato

log = logging.getLogger(__name__)

AJUDA = (
    "Eu sou o professor do rastreador.\n\n"
    "Uma vez por dia eu pego um alerta de verdade e pergunto para onde "
    "<b>você</b> acha que o preço vai. Seu palpite fica guardado, e depois eu "
    "volto com o que aconteceu — e com a explicação.\n\n"
    "Palpite registrado <b>antes</b> do resultado é o que separa estudar de "
    "achar que sabia depois que já aconteceu.\n\n"
    "<b>/aula</b> — a próxima aula do curso (são cinco)\n"
    "<b>/aulas</b> — a lista, com a sua marcada\n"
    "<b>/quiz</b> — perguntar agora, sem esperar a hora\n"
    "<b>/placar</b> — como você está indo, contra o programa e contra o mercado\n"
    "\n"
    "<b>/carteira</b> — sua carteira de papel\n"
    "<b>/comprar 200 TRX</b> — compra de mentira, com taxa de verdade\n"
    "<b>/vender TRX</b> — fecha a posição\n"
    "\n"
    "<b>/ajuda</b> — este texto"
)

SEM_PRECO = (
    "Não consegui a cotação agora — a corretora não respondeu.\n"
    "<b>A compra não foi feita.</b> Tente de novo em instantes."
)

USO_COMPRAR = (
    "Escreva assim: <code>/comprar 200 TRX</code>\n"
    "(quanto, e o quê)"
)

USO_VENDER = "Escreva assim: <code>/vender TRX</code>"

NAO_ENTENDI = (
    "Ainda não sei conversar — por enquanto eu entendo os botões do quiz e "
    "poucos comandos.\n"
    "Digite /ajuda para ver o que já funciona."
)

AVISO = {
    banco.JA_RESPONDIDO: "Você já respondeu essa. O palpite vale só uma vez.",
    banco.INEXISTENTE: "Essa pergunta não está mais no caderno.",
    banco.INVALIDO: "Não entendi esse botão.",
}


def _tratar_clique(
    conexao: sqlite3.Connection,
    token: str,
    config: dict,
    clique: conversa.Clique,
) -> None:
    aula_lida = botoes.ler_aula(clique.dado)
    if aula_lida is not None:
        _fechar_aula(conexao, token, clique, aula_lida)
        return

    lido = botoes.ler_palpite(clique.dado)
    if lido is None:
        conversa.confirmar_clique(token, clique.resposta_id, AVISO[banco.INVALIDO])
        log.warning("Botao desconhecido: %r", clique.dado)
        return

    palpite_id, escolha = lido
    situacao = banco.responder(conexao, palpite_id, escolha)

    if situacao != banco.GRAVADO:
        conversa.confirmar_clique(token, clique.resposta_id, AVISO[situacao])
        return

    conversa.confirmar_clique(
        token, clique.resposta_id, f"Anotado: {botoes.ROTULO[escolha]}."
    )
    # Botao respondido some da tela: palpite so vale antes do resultado
    if clique.mensagem_id:
        conversa.remover_botoes(token, clique.chat_id, clique.mensagem_id)
    log.info("Palpite %d: %s", palpite_id, escolha)

    # A aula so pode vir DEPOIS do palpite estar gravado. Antes, ela ancoraria
    # a resposta: bastaria copiar o programa. Depois, nao contamina nada -
    # o banco ja nao aceita troca.
    alerta = banco.alerta_do_palpite(conexao, palpite_id)
    if alerta is None:
        return
    revelacao = quiz.aposta(alerta, config)
    if revelacao:
        conversa.enviar(token, clique.chat_id, revelacao)


FIM_DO_CURSO = (
    "\U0001F393 <b>Você terminou as cinco aulas.</b>\n\n"
    "Daqui para frente o aprendizado é o quiz do dia e o /placar — teoria "
    "sem caso real não gruda.\n\n"
    "As aulas continuam abertas: /aulas lista todas, e você pode reler "
    "quantas vezes quiser."
)


def _fechar_aula(
    conexao: sqlite3.Connection,
    token: str,
    clique: conversa.Clique,
    aula_lida: int,
) -> None:
    """Botao de fim de aula: destrava a seguinte e ja manda.

    So avanca se a aula fechada for a do nivel atual. Sem isso, reler uma aula
    antiga e apertar o botao empurraria o aluno para frente de novo.
    """
    atual = curriculo.nivel(conexao)
    if aula_lida != atual:
        conversa.confirmar_clique(
            token, clique.resposta_id, "Essa aula você já tinha fechado."
        )
        return

    if curriculo.concluiu(conexao):
        conversa.confirmar_clique(token, clique.resposta_id, "Curso concluído!")
        conversa.enviar(token, clique.chat_id, FIM_DO_CURSO)
        return

    novo = curriculo.avancar(conexao)
    conversa.confirmar_clique(token, clique.resposta_id, f"Aula {novo} liberada.")
    if clique.mensagem_id:
        conversa.remover_botoes(token, clique.chat_id, clique.mensagem_id)
    _mandar_aula(conexao, token, clique.chat_id)
    log.info("Aluno avancou para a aula %d", novo)


def _mandar_aula(conexao: sqlite3.Connection, token: str, chat_id: str) -> None:
    numero = curriculo.nivel(conexao)
    texto = curriculo.texto(conexao, numero)
    if texto is None:
        return

    botao = None if curriculo.concluiu(conexao) else botoes.botao_proxima_aula(numero)
    conversa.enviar(token, chat_id, texto, botoes=botao)


def _comprar(conexao, token, config, frase, argumentos: list[str]) -> None:
    if len(argumentos) < 2:
        conversa.enviar(token, frase.chat_id, USO_COMPRAR)
        return

    try:
        valor = float(argumentos[0].replace(",", "."))
    except ValueError:
        conversa.enviar(token, frase.chat_id, USO_COMPRAR)
        return

    ativo = precos.normalizar(argumentos[1], config)
    try:
        preco = precos.agora(ativo, config)
    except precos.SemPreco:
        conversa.enviar(token, frase.chat_id, SEM_PRECO)
        return

    try:
        posicao = carteira.comprar(conexao, config, ativo, valor, preco)
    except carteira.ErroDaCarteira as erro:
        conversa.enviar(token, frase.chat_id, str(erro))
        return

    conversa.enviar(
        token, frase.chat_id,
        carteira.texto_compra(posicao, config, carteira.saldo(conexao, config)),
    )


def _vender(conexao, token, config, frase, argumentos: list[str]) -> None:
    if not argumentos:
        conversa.enviar(token, frase.chat_id, USO_VENDER)
        return

    ativo = precos.normalizar(argumentos[0], config)
    if carteira.posicao_de(conexao, ativo) is None:
        conversa.enviar(token, frase.chat_id, f"Você não tem {ativo} na carteira.")
        return

    try:
        preco = precos.agora(ativo, config)
    except precos.SemPreco:
        conversa.enviar(token, frase.chat_id, SEM_PRECO)
        return

    posicao, variacao, liquido = carteira.vender(conexao, config, ativo, preco)
    conversa.enviar(
        token, frase.chat_id,
        carteira.texto_venda(posicao, variacao, liquido, config, preco),
    )


def _carteira(conexao, token, config, frase) -> None:
    """Busca a cotacao de cada posicao aberta. Falha de rede nao esconde a carteira."""
    cotacoes: dict[str, float] = {}
    for posicao in carteira.abertas(conexao):
        try:
            cotacoes[posicao.ativo] = precos.agora(posicao.ativo, config)
        except precos.SemPreco:
            continue
    conversa.enviar(
        token, frase.chat_id, carteira.texto_carteira(conexao, config, cotacoes)
    )


def _tratar_frase(
    conexao: sqlite3.Connection,
    token: str,
    config: dict,
    frase: conversa.Frase,
) -> None:
    # "/ajuda@MeuBot" e como o Telegram manda comando dentro de grupo
    pedacos = frase.texto.split() if frase.texto else []
    comando = pedacos[0].lower().split("@")[0] if pedacos else ""
    argumentos = pedacos[1:]

    if comando in ("/start", "/ajuda", "/help"):
        conversa.enviar(token, frase.chat_id, AJUDA)
    elif comando == "/quiz":
        # Sob demanda nao gasta a pergunta do dia: a marca no banco nao e tocada
        if quiz.perguntar(conexao, token, frase.chat_id, config) is None:
            conversa.enviar(token, frase.chat_id, quiz.SEM_ALERTA)
    elif comando == "/placar":
        conversa.enviar(
            token, frase.chat_id, formato.placar(placar.texto(conexao, config))
        )
    elif comando == "/aula":
        _mandar_aula(conexao, token, frase.chat_id)
    elif comando == "/aulas":
        conversa.enviar(token, frase.chat_id, curriculo.indice(conexao))
    elif comando == "/carteira":
        _carteira(conexao, token, config, frase)
    elif comando == "/comprar":
        _comprar(conexao, token, config, frase, argumentos)
    elif comando == "/vender":
        _vender(conexao, token, config, frase, argumentos)
    else:
        conversa.enviar(token, frase.chat_id, NAO_ENTENDI)


def uma_rodada(
    conexao: sqlite3.Connection,
    segredos: Segredos,
    config: dict,
    espera: int = 25,
) -> int:
    """Escuta uma vez e trata o que chegou. Devolve quantos eventos vieram.

    Se um evento estourar, o laco segue e o offset anda mesmo assim: perder um
    clique e melhor do que travar a fila repetindo o mesmo erro para sempre.
    """
    token = segredos.token
    desde = banco.ultimo_update(conexao)
    eventos, ultimo = conversa.ouvir(token, desde, espera)

    for evento in eventos:
        try:
            if isinstance(evento, conversa.Clique):
                _tratar_clique(conexao, token, config, evento)
            else:
                _tratar_frase(conexao, token, config, evento)
        except Exception:
            log.exception("Falha ao tratar %r", evento)

    if ultimo is not None and ultimo != desde:
        banco.guardar_update(conexao, ultimo)
    return len(eventos)
