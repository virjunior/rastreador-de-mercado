"""O quiz do dia: uma pergunta, uma vez por dia, sobre um alerta de verdade.

Nao e um quiz por alerta. Aula empurrada em cima de cada alerta dobraria as
mensagens e emboladaria a conversa - a decisao de 10/08 foi digest diario mais
comandos sob demanda (ver aprender/README.md).

O horario segue o mesmo desenho do placar semanal, e pelo mesmo motivo: se o
computador estiver desligado na hora marcada, a pergunta sai na primeira volta
depois disso, em vez de o dia inteiro passar em branco.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone, tzinfo
from html import escape

from professor import banco, botoes
from professor import telegram as conversa
from rastreador.alertas import filtro, formato
from rastreador.config import buscar, fuso
from rastreador.historico import banco as banco_rastreador

log = logging.getLogger(__name__)

CHAVE_ULTIMO_QUIZ = "professor.ultimo_quiz"

# Quando contar em que lado o programa apostou
JUNTO, DEPOIS, NUNCA = "junto", "depois", "nunca"


def quando_mostrar_aposta(config: dict) -> str:
    """Padrao: DEPOIS - a pergunta sai seca e a aposta vem no clique.

    JUNTO ancora a resposta: da para so copiar o programa. NUNCA tira a ancora
    mas leva junto o conteudo, e a pergunta vira cara ou coroa sem aula
    nenhuma. DEPOIS fica com as duas coisas ao custo de uma mensagem a mais.
    """
    valor = str(buscar(config, "professor.quiz.quando_mostrar_aposta", DEPOIS)).lower()
    return valor if valor in (JUNTO, DEPOIS, NUNCA) else DEPOIS


def _bloco_aposta(alerta: banco_rastreador.AlertaGravado) -> list[str]:
    """Em que lado o programa apostou e por que."""
    linha = f"O programa apostou em <b>{escape(alerta.direcao)}</b>"
    if alerta.score is not None:
        linha += (f" (score {alerta.score:+.2f}, regra "
                  f"{escape(alerta.regra_principal or '—')})")

    linhas = [linha + "."]
    motivos = alerta.detalhes.get("motivos") or []
    linhas.extend(f"• {escape(str(motivo))}" for motivo in motivos)
    return linhas


# ----------------------------------------------------------------------------
# Quando perguntar
# ----------------------------------------------------------------------------

def horario_alvo(config: dict, agora: datetime) -> datetime:
    """A ultima vez que a hora configurada ja passou, devolvido em UTC.

    Com "09:00", as 14h devolve hoje de manha; as 07h devolve ontem de manha.
    E esse instante que vira a marca no banco: enquanto a marca for anterior a
    ele, a pergunta de hoje ainda nao saiu.
    """
    local = agora.astimezone(fuso(config))
    hora, _, minuto = str(buscar(config, "professor.quiz.hora", "09:00")).partition(":")
    alvo = local.replace(
        hour=int(hora), minute=int(minuto or 0), second=0, microsecond=0
    )
    if alvo > local:  # a hora de hoje ainda nao chegou: vale a de ontem
        alvo -= timedelta(days=1)
    return alvo.astimezone(timezone.utc)


def deve_perguntar(conexao: sqlite3.Connection, config: dict, agora: datetime) -> bool:
    """A pergunta de hoje ainda nao saiu?

    Na primeira execucao de todas ela sai de imediato - de proposito, igual ao
    placar semanal. O silencio noturno do rastreador vale aqui tambem: ninguem
    quer responder quiz as tres da manha.
    """
    if not buscar(config, "professor.ativo", True):
        return False
    if not buscar(config, "professor.quiz.ativo", True):
        return False
    if filtro.em_silencio(config, agora):
        return False

    alvo = horario_alvo(config, agora)
    ultimo = banco_rastreador.ler_estado(conexao, CHAVE_ULTIMO_QUIZ)
    if not ultimo:
        return True
    return datetime.fromisoformat(ultimo) < alvo


def marcar_perguntado(conexao: sqlite3.Connection, config: dict, agora: datetime) -> None:
    banco_rastreador.gravar_estado(
        conexao, CHAVE_ULTIMO_QUIZ, horario_alvo(config, agora).isoformat()
    )


# ----------------------------------------------------------------------------
# Sobre o que perguntar
# ----------------------------------------------------------------------------

def escolher_alerta(
    conexao: sqlite3.Connection,
    config: dict,
    agora: datetime,
) -> banco_rastreador.AlertaGravado | None:
    """O alerta mais recente que ainda nao virou pergunta.

    So sinal, nunca descoberta: moeda nova sai sempre como ALTA depois de ja ter
    subido 200%, entao "sobe ou cai?" ali nao ensina nada.

    Alerta velho tambem nao serve - o preco de ontem ja andou, e o palpite seria
    sobre um numero que nao existe mais. Mesmo motivo do idade_maxima_horas da
    fila de envio.
    """
    idade_maxima = float(buscar(config, "professor.quiz.idade_maxima_horas", 12))
    limite = (agora - timedelta(hours=idade_maxima)).isoformat()

    linha = conexao.execute(
        """SELECT a.* FROM alertas a
           WHERE a.origem = 'sinal'
             AND a.momento >= ?
             AND NOT EXISTS (SELECT 1 FROM palpites p WHERE p.alerta_id = a.id)
           ORDER BY a.momento DESC
           LIMIT 1""",
        (limite,),
    ).fetchone()
    return banco_rastreador.montar(linha) if linha else None


def texto(
    alerta: banco_rastreador.AlertaGravado,
    config: dict,
    fuso_local: tzinfo = timezone.utc,
) -> str:
    """A pergunta. O que ela NAO diz importa tanto quanto o que diz.

    Nada aqui pode sugerir o resultado. A aposta do programa so entra se o
    config pedir JUNTO; no padrao ela vem depois do clique, em aposta().
    """
    janela = int(buscar(config, "professor.quiz.janela_horas", 24))
    local = alerta.momento.astimezone(fuso_local)

    linhas = [
        "\U0001F393 <b>Quiz do dia</b>",
        "",
        f"<b>{escape(alerta.ativo)}</b>, agora a "
        f"<code>{formato.preco(alerta.preco)}</code>.",
    ]

    if quando_mostrar_aposta(config) == JUNTO:
        linhas.append("")
        linhas.extend(_bloco_aposta(alerta))

    linhas += [
        "",
        f"E <b>você</b>: daqui a {janela} horas, o preço vai estar mais alto ou "
        "mais baixo?",
        "",
        "<i>Responda antes de saber o resultado — é isso que separa estudar de "
        "achar que sabia depois.</i>",
        "",
        f"<i>{local:%d/%m %H:%M}  //  {alerta.momento:%d/%m %H:%M} UTC  //  "
        f"#{alerta.id}</i>",
    ]
    return "\n".join(linhas)


def aposta(alerta: banco_rastreador.AlertaGravado, config: dict) -> str | None:
    """O que o programa achou, revelado DEPOIS do palpite estar guardado.

    E aqui que a aula acontece sem estragar a medida: o palpite ja esta no
    banco e nao pode mais mudar, entao ver o raciocinio do programa nao
    contamina nada.
    """
    if quando_mostrar_aposta(config) != DEPOIS:
        return None

    return "\n".join([
        f"\U0001F440 <b>O que o programa achou</b> — {escape(alerta.ativo)}",
        "",
        *_bloco_aposta(alerta),
        "",
        "<i>Isso não é o resultado — é só a leitura dele. O placar deste "
        "programa vive perto de 50%: indicador mostra o que já aconteceu, "
        "não o que vem.</i>",
    ])


SEM_ALERTA = (
    "Não tenho alerta novo o bastante para perguntar agora.\n\n"
    "O rastreador precisa ter gerado um sinal nas últimas horas — se ele está "
    "quieto, é porque o mercado está sem nada digno de alerta. Tento de novo "
    "sozinho quando aparecer."
)


# ----------------------------------------------------------------------------
# Perguntar
# ----------------------------------------------------------------------------

def perguntar(
    conexao: sqlite3.Connection,
    token: str,
    chat_id: str,
    config: dict,
    agora: datetime | None = None,
) -> int | None:
    """Escolhe o alerta, manda a pergunta com os botoes e devolve o id do palpite.

    Devolve None se nao havia alerta para perguntar ou se o envio falhou. Nos
    dois casos nada e marcado: quem chama decide se tenta de novo.
    """
    agora = agora or datetime.now(timezone.utc)
    alerta = escolher_alerta(conexao, config, agora)
    if alerta is None:
        return None

    janela = int(buscar(config, "professor.quiz.janela_horas", 24))
    palpite_id = banco.abrir(
        conexao, alerta_id=alerta.id, momento=agora, janela_horas=janela
    )

    mensagem_id = conversa.enviar(
        token, chat_id,
        texto(alerta, config, fuso(config)),
        botoes=botoes.botoes_do_palpite(palpite_id),
    )
    if mensagem_id is None:
        # A pergunta fica no banco sem mensagem: na proxima tentativa o alerta
        # nao volta a ser escolhido, mas o palpite tambem nao trava nada.
        log.warning("Nao consegui enviar o quiz do alerta #%d", alerta.id)
        return None

    banco.anotar_mensagem(conexao, palpite_id, mensagem_id)
    log.info("Quiz #%d enviado sobre o alerta #%d (%s)",
             palpite_id, alerta.id, alerta.ativo)
    return palpite_id
