"""Uma rodada completa do rastreador.

Sequencia de cada execucao:
    1. coleta os precos
    2. calcula os sinais
    3. descarta o que ja foi alertado ha pouco (cooldown) e respeita o teto diario
    4. grava os alertas no banco
    5. confere os alertas antigos (1h, 24h, 7 dias)
    6. entrega no Telegram o que ainda nao foi entregue
    7. gera o placar semanal se o da semana ainda nao saiu

Sem token no .env, ou com o Telegram desligado no config, os passos de envio
sao pulados sem erro: os alertas continuam no banco e em dados/alertas.txt.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Any

import requests

from rastreador import regras
from rastreador.alertas import filtro, formato, telegram
from rastreador.coleta import cripto, descoberta, sentimento
from rastreador.config import RAIZ, Segredos, buscar, carregar_segredos, fuso
from rastreador.historico import banco, conferencia, relatorio

log = logging.getLogger(__name__)

ARQUIVO_ALERTAS = RAIZ / "dados" / "alertas.txt"


@dataclass
class Resultado:
    """O que aconteceu na rodada, para quem chamou decidir o que fazer."""

    sinais_avaliados: int = 0
    alertas_novos: list[int] = field(default_factory=list)
    descartados_cooldown: int = 0
    descartados_teto: int = 0
    conferencias: dict[str, int] = field(default_factory=dict)
    moedas_novas: int = 0
    relatorio_semanal: str | None = None
    enviados: int = 0
    em_silencio: bool = False


# ----------------------------------------------------------------------------
# Precos atuais para a conferencia
# ----------------------------------------------------------------------------

def _criar_buscador_de_preco(exchange, chave_coingecko: str | None):
    """Devolve a funcao que a conferencia usa para saber o preco no instante alvo.

    O preco NAO e o de agora: e o do momento do alerta somado a janela. Assim,
    se o computador ficar desligado e a checagem de 1h so acontecer no dia
    seguinte, ela ainda registra o preco de uma hora depois do alerta.
    """

    def buscar_preco(alerta: banco.AlertaGravado, horas: int) -> float | None:
        alvo = alerta.momento + timedelta(hours=horas)
        # Preco futuro nao existe: a conferencia so chama isso com alvo no passado
        if alvo > datetime.now(timezone.utc):
            return None

        if alerta.origem == "descoberta":
            return _preco_coingecko_em(
                alerta.detalhes.get("coingecko_id"), alvo, chave_coingecko
            )

        if exchange is None:
            return None
        return _preco_exchange_em(exchange, alerta.ativo, alvo)

    return buscar_preco


def _preco_exchange_em(exchange, simbolo: str, alvo: datetime) -> float | None:
    """Fechamento do candle de 1 minuto que contem o instante alvo."""
    inicio = int(alvo.timestamp() * 1000)
    candles = exchange.fetch_ohlcv(simbolo, timeframe="1m", since=inicio, limit=2)
    if not candles:
        return None
    return float(candles[0][4])


def _preco_coingecko_em(
    moeda_id: str | None,
    alvo: datetime,
    chave: str | None,
) -> float | None:
    """Cotacao mais proxima do instante alvo, dentro de uma janela de duas horas."""
    if not moeda_id:
        return None

    cabecalhos = {"x-cg-demo-api-key": chave} if chave else {}
    marca = alvo.timestamp()
    resposta = requests.get(
        f"https://api.coingecko.com/api/v3/coins/{moeda_id}/market_chart/range",
        params={"vs_currency": "usd", "from": int(marca - 3600), "to": int(marca + 3600)},
        headers=cabecalhos,
        timeout=20,
    )
    resposta.raise_for_status()
    precos = resposta.json().get("prices") or []
    if not precos:
        return None

    mais_proximo = min(precos, key=lambda ponto: abs(ponto[0] / 1000 - marca))
    return float(mais_proximo[1])


# ----------------------------------------------------------------------------
# Gravacao dos alertas
# ----------------------------------------------------------------------------

def _regra_principal(sinal: regras.Sinal) -> str:
    """A regra que mais contribuiu para o score, na direcao do sinal."""
    sentido = 1 if sinal.direcao == regras.ALTA else -1
    candidatas = [c for c in sinal.componentes if c.nota * sentido > 0]
    if not candidatas:
        return "(sem regra dominante)"
    return max(candidatas, key=lambda c: abs(c.nota) * c.peso).nome


def _anotar_no_arquivo(texto: str) -> None:
    ARQUIVO_ALERTAS.parent.mkdir(parents=True, exist_ok=True)
    with ARQUIVO_ALERTAS.open("a", encoding="utf-8") as arquivo:
        arquivo.write(texto + "\n")


def _carimbo(agora: datetime, fuso_local: tzinfo) -> str:
    """Hora local e UTC lado a lado, igual ao rodape do Telegram.

    Este arquivo serve para conferir alertas depois; o banco e o log so falam
    UTC, entao as duas horas juntas evitam comparar coisa errada.
    """
    return (f"{agora.astimezone(fuso_local):%d/%m %H:%M}  //  "
            f"{agora:%d/%m %H:%M} UTC")


def _gravar_sinais(
    conexao,
    sinais: list[regras.Sinal],
    config: dict,
    resultado: Resultado,
) -> None:
    cooldown = float(buscar(config, "alertas.cooldown_horas", 6))
    teto_diario = int(buscar(config, "alertas.maximo_por_dia", 20))
    fuso_local = fuso(config)

    for sinal in sinais:
        if not sinal.alerta:
            continue
        if banco.houve_alerta_recente(conexao, sinal.ativo, sinal.direcao, cooldown):
            resultado.descartados_cooldown += 1
            continue
        if banco.quantidade_nas_ultimas_horas(conexao, 24) >= teto_diario:
            resultado.descartados_teto += 1
            continue

        alerta_id = banco.registrar(
            conexao,
            ativo=sinal.ativo,
            direcao=sinal.direcao,
            preco=sinal.preco,
            origem="sinal",
            score=sinal.score,
            forca=sinal.forca,
            regra_principal=_regra_principal(sinal),
            detalhes={
                "motivos": sinal.motivos,
                "componentes": {c.nome: c.nota for c in sinal.componentes},
            },
        )
        resultado.alertas_novos.append(alerta_id)
        _anotar_no_arquivo(
            f"{_carimbo(datetime.now(timezone.utc), fuso_local)}  #{alerta_id}  "
            f"{sinal.resumo()}  | " + " | ".join(sinal.motivos)
        )


def _gravar_descobertas(conexao, achados: list, config: dict, resultado: Resultado) -> None:
    cooldown = float(buscar(config, "alertas.cooldown_horas", 6))
    fuso_local = fuso(config)

    for moeda in achados:
        ativo = moeda.simbolo.upper()
        if banco.houve_alerta_recente(conexao, ativo, "ALTA", cooldown * 4):
            resultado.descartados_cooldown += 1
            continue

        alerta_id = banco.registrar(
            conexao,
            ativo=ativo,
            direcao="ALTA",
            preco=moeda.preco,
            origem="descoberta",
            score=None,
            forca=moeda.classificacao_risco,
            regra_principal="descoberta",
            detalhes={
                "coingecko_id": moeda.id,
                "nome": moeda.nome,
                "nota_risco": moeda.nota_risco,
                "variacao_7d": moeda.variacao_7d,
                "dias_de_vida": moeda.dias_de_vida,
                "exchanges": moeda.exchanges,
                "fatores_risco": moeda.fatores_risco,
            },
        )
        resultado.alertas_novos.append(alerta_id)
        resultado.moedas_novas += 1
        _anotar_no_arquivo(
            f"{_carimbo(datetime.now(timezone.utc), fuso_local)}  #{alerta_id}  "
            f"MOEDA NOVA {moeda.nome} ({ativo})  {moeda.variacao_7d:+.0f}% em 7d  "
            f"risco {moeda.nota_risco}/100"
        )


# ----------------------------------------------------------------------------
# Entrega no Telegram
# ----------------------------------------------------------------------------

def _entregar_pendentes(
    conexao,
    config: dict,
    segredos: Segredos,
    agora: datetime,
    resultado: Resultado,
) -> None:
    """Envia os alertas que ainda nao foram entregues e marca cada um no banco.

    A fila e a propria coluna `enviado`: se o envio falhar, ou se estivermos no
    silencio noturno, o alerta simplesmente fica para a proxima rodada.
    """
    if not buscar(config, "alertas.telegram.ativo", False):
        return
    if not segredos.telegram_pronto:
        log.info("Telegram sem token ou chat_id no .env: alertas so no banco")
        return

    pendentes = banco.nao_enviados(conexao)
    if not pendentes:
        return

    if filtro.em_silencio(config, agora):
        resultado.em_silencio = True
        if filtro.acumula_no_silencio(config):
            log.info("Silencio noturno: %d alertas guardados", len(pendentes))
            return
        for alerta in pendentes:  # sem acumular, o que nasce na madrugada morre la
            banco.marcar_enviado(conexao, alerta.id)
        log.info("Silencio noturno sem acumular: %d alertas descartados", len(pendentes))
        return

    idade_maxima = float(buscar(config, "alertas.telegram.idade_maxima_horas", 12))
    teto = int(buscar(config, "alertas.telegram.maximo_por_rodada", 10))
    token, chat_id = segredos.telegram_token, segredos.telegram_chat_id

    # Alerta velho nao ajuda ninguem: o preco de 20 horas atras ja mudou
    vencidos = {
        a.id for a in pendentes if agora - a.momento > timedelta(hours=idade_maxima)
    }
    for alerta_id in vencidos:
        banco.marcar_enviado(conexao, alerta_id)
    if vencidos:
        log.info("%d alertas vencidos (mais de %.0fh) nao foram enviados",
                 len(vencidos), idade_maxima)

    fila = [a for a in pendentes if a.id not in vencidos][:teto]
    if not fila:
        return

    if len(fila) > 1:
        telegram.enviar(token, chat_id, formato.acumulados(len(fila)))

    fuso_local = fuso(config)
    for alerta in fila:
        if telegram.enviar(token, chat_id, formato.alerta(alerta, fuso_local)):
            banco.marcar_enviado(conexao, alerta.id)
            resultado.enviados += 1

    if resultado.enviados:
        log.info("Telegram: %d alertas entregues", resultado.enviados)


# ----------------------------------------------------------------------------
# Rodada
# ----------------------------------------------------------------------------

def rodar_uma_vez(config: dict[str, Any], com_descoberta: bool = True) -> Resultado:
    """Executa a rodada inteira e devolve o resumo do que aconteceu."""
    resultado = Resultado()
    segredos = carregar_segredos()
    conexao = banco.conectar(config)

    try:
        timeframe = buscar(config, "ativos.cripto.timeframe", "1h")
        historico = cripto.coletar(config)
        indice = sentimento.coletar(config)

        sinais = regras.avaliar_todos(historico, config, timeframe)
        sinais = regras.filtrar_por_sentimento(sinais, indice, config)
        resultado.sinais_avaliados = len(sinais)
        _gravar_sinais(conexao, sinais, config, resultado)

        if com_descoberta:
            achados = descoberta.coletar(config, segredos.coingecko_api_key)
            _gravar_descobertas(conexao, achados, config, resultado)

        exchange = None
        try:
            exchange = cripto.conectar(buscar(config, "ativos.cripto.exchange", "binance"))
        except Exception as erro:
            log.warning("Sem conexao com a exchange para conferir precos: %s", erro)

        resultado.conferencias = conferencia.conferir_pendentes(
            conexao, _criar_buscador_de_preco(exchange, segredos.coingecko_api_key), config
        )

        agora = datetime.now(timezone.utc)
        _entregar_pendentes(conexao, config, segredos, agora, resultado)

        if relatorio.deve_gerar_placar(conexao, config, agora):
            resultado.relatorio_semanal = relatorio.texto(conexao)
            relatorio.gerar_csv(conexao, config)
            relatorio.marcar_placar_gerado(conexao, config, agora)
            if buscar(config, "alertas.telegram.ativo", False) and segredos.telegram_pronto:
                telegram.enviar(
                    segredos.telegram_token,
                    segredos.telegram_chat_id,
                    formato.placar(resultado.relatorio_semanal),
                )

        log.info(
            "Rodada concluida: %d alertas novos, %d por cooldown, %d por teto diario",
            len(resultado.alertas_novos), resultado.descartados_cooldown,
            resultado.descartados_teto,
        )
        return resultado
    finally:
        conexao.close()
