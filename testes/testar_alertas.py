"""Entrega dos alertas: silencio noturno, fila, formato das mensagens.

O envio de verdade nunca acontece aqui: telegram.enviar e trocado por uma
funcao que so guarda o texto numa lista.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador import principal  # noqa: E402
from rastreador.alertas import filtro, formato, telegram  # noqa: E402
from rastreador.historico import banco  # noqa: E402
from testes.ajuda import (  # noqa: E402
    SAO_PAULO, banco_em_memoria, checar, preparar_saida, resultado, titulo, utc,
)

CONFIG = {
    "geral": {"fuso_horario": "America/Sao_Paulo"},
    "alertas": {
        "telegram": {"ativo": True, "maximo_por_rodada": 3, "idade_maxima_horas": 12},
        "silencio_noturno": {"ativo": True, "inicio": "23:00", "fim": "07:00",
                             "acumular": True},
    },
}


class SegredosFalsos:
    telegram_token = "token"
    telegram_chat_id = "chat"
    telegram_pronto = True


class SemToken:
    telegram_token = None
    telegram_chat_id = None
    telegram_pronto = False


def testar_silencio() -> None:
    titulo("silencio noturno (23:00 as 07:00, hora de Sao Paulo)")
    for rotulo, momento, esperado in [
        ("14:00 pode enviar", utc(2026, 8, 10, 14), False),
        ("22:59 pode enviar", utc(2026, 8, 10, 22, 59), False),
        ("23:00 em silencio", utc(2026, 8, 10, 23), True),
        ("03:00 em silencio (atravessou a meia-noite)", utc(2026, 8, 11, 3), True),
        ("06:59 em silencio", utc(2026, 8, 11, 6, 59), True),
        ("07:00 acabou o silencio", utc(2026, 8, 11, 7), False),
    ]:
        checar(rotulo, filtro.em_silencio(CONFIG, momento), esperado)

    desligado = {"geral": {}, "alertas": {"silencio_noturno": {"ativo": False}}}
    checar("desligado no config: 03:00 pode enviar",
           filtro.em_silencio(desligado, utc(2026, 8, 11, 3)), False)


def testar_preco() -> None:
    titulo("preco: 4 algarismos significativos, nunca uma string quebrada")
    for rotulo, valor, esperado in [
        ("acima de 100 leva separador de milhar", 64231.5, "64,231.50"),
        ("entre 1 e 100 sai com 4 casas", 3.3081, "3.3081"),
        ("abaixo de 1 mantem os significativos", 0.00002731, "0.00002731"),
        ("meio dolar nao encolhe para 0.5", 0.50, "0.5000"),
        ("um decimo nao encolhe para 0.1", 0.10, "0.1000"),
        ("token de fracao de centavo", 0.047, "0.04700"),
        ("no limite da forma decimal", 1e-8, "0.00000001000"),
        ("abaixo do limite vira cientifica", 0.000000001, "1.000e-09"),
        ("preco zero nao quebra", 0.0, "0.0000"),
    ]:
        checar(rotulo, formato.preco(valor), esperado)

    # O defeito original: rstrip("0") em "0.00000000" deixava so o ponto
    for valor in [0.0, 1e-12, 1e-9, 1e-8, 0.10, 0.50, 0.00002731, 3.5, 1e9]:
        checar(f"{valor:g} nao termina em ponto",
               formato.preco(valor).endswith("."), False)


def testar_formato() -> None:
    titulo("formato das mensagens")
    sinal = banco.AlertaGravado(
        id=7, momento=datetime(2026, 8, 10, 0, 12, tzinfo=timezone.utc),
        ativo="TRX/USDT", origem="sinal", direcao="BAIXA", score=-0.28,
        preco=0.3308, regra_principal="rsi", forca="fraco",
        detalhes={"motivos": ["RSI 70 - sobrecomprado"]},
    )
    texto = formato.alerta(sinal, SAO_PAULO)
    checar("mostra o ativo", "TRX/USDT" in texto)
    checar("mostra o score", "-0.28" in texto)
    checar("preco com 4 casas", "0.3308" in texto)
    checar("hora local antes da UTC",
           "09/08 21:12  //  10/08 00:12 UTC" in texto)

    moeda = banco.AlertaGravado(
        id=8, momento=datetime(2026, 8, 10, 0, 12, tzinfo=timezone.utc), ativo="XYZ",
        origem="descoberta", direcao="ALTA", score=None, preco=0.00002731,
        regra_principal="descoberta", forca="risco alto",
        detalhes={"nome": "Moeda <Teste> & Cia", "nota_risco": 62,
                  "variacao_7d": 240.0, "dias_de_vida": 45,
                  "fatores_risco": ["listada em 2 exchanges"]},
    )
    texto_moeda = formato.alerta(moeda, SAO_PAULO)
    checar("escapa HTML do nome", "&lt;Teste&gt; &amp; Cia" in texto_moeda)
    checar("avisa que nao e recomendacao", "não recomendação" in texto_moeda)
    checar("preco pequeno nao vira zero", "0.00002731" in texto_moeda)
    checar("idade real aparece em dias", "Idade: 45 dias" in texto_moeda)

    antiga = banco.AlertaGravado(
        id=9, momento=datetime(2026, 8, 10, tzinfo=timezone.utc), ativo="BICO",
        origem="descoberta", direcao="ALTA", score=None, preco=0.047,
        regra_principal="descoberta", forca="risco medio",
        detalhes={"nome": "Biconomy", "nota_risco": 33, "dias_de_vida": 364},
    )
    checar("teto do historico do CoinGecko vira 'mais de 1 ano'",
           "Idade: mais de 1 ano" in formato.alerta(antiga, SAO_PAULO))

    checar("placar vai dentro de <pre>", formato.placar("a  b").startswith("<pre>"))
    checar("aviso da fila nao inventa motivo", "noite" not in formato.acumulados(9))


def testar_fatiamento() -> None:
    titulo("mensagem longa e cortada sem perder conteudo")
    longo = "\n".join(f"linha {i} " + "x" * 100 for i in range(200))
    pedacos = telegram.fatiar(longo)
    checar("quebrou em mais de um pedaco", len(pedacos) > 1)
    checar("nenhum pedaco passa do limite",
           all(len(p) <= telegram.LIMITE_MENSAGEM for p in pedacos))
    checar("nada foi perdido", "".join(pedacos), longo)
    checar("texto curto continua inteiro", telegram.fatiar("oi"), ["oi"])


def testar_fila() -> None:
    titulo("fila de envio")
    conexao = banco_em_memoria()
    agora = utc(2026, 8, 11, 14)

    for i in range(5):
        banco.registrar(conexao, ativo=f"A{i}/USDT", direcao="ALTA", preco=1.0,
                        momento=agora - timedelta(minutes=5 * i))
    velho = banco.registrar(conexao, ativo="VELHO/USDT", direcao="ALTA", preco=1.0,
                            momento=agora - timedelta(hours=30))

    enviadas: list[str] = []
    original = telegram.enviar
    telegram.enviar = lambda token, chat, texto: (enviadas.append(texto), True)[1]
    try:
        r = principal.Resultado()
        principal._entregar_pendentes(conexao, CONFIG, SegredosFalsos(), agora, r)
        checar("respeita o teto de 3 por rodada", r.enviados, 3)
        checar("manda o aviso de fila junto", len(enviadas), 4)
        checar("alerta vencido e marcado sem ser enviado",
               conexao.execute("SELECT enviado FROM alertas WHERE id = ?",
                               (velho,)).fetchone()["enviado"], 1)
        checar("os 2 que sobraram continuam na fila",
               len(banco.nao_enviados(conexao)), 2)

        noite = principal.Resultado()
        principal._entregar_pendentes(conexao, CONFIG, SegredosFalsos(),
                                      utc(2026, 8, 12, 3), noite)
        checar("silencio nao envia", noite.enviados, 0)
        checar("silencio avisa na tela", noite.em_silencio)
        checar("silencio nao consome a fila", len(banco.nao_enviados(conexao)), 2)

        sem_token = principal.Resultado()
        principal._entregar_pendentes(conexao, CONFIG, SemToken(), agora, sem_token)
        checar("sem token nao envia e nao quebra", sem_token.enviados, 0)
        checar("sem token preserva a fila", len(banco.nao_enviados(conexao)), 2)
    finally:
        telegram.enviar = original
        conexao.close()


def main() -> int:
    preparar_saida()
    testar_silencio()
    testar_preco()
    testar_formato()
    testar_fatiamento()
    testar_fila()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
