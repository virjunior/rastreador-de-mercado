"""Deixa o rastreador rodando sozinho, em laco, ate voce fechar a janela.

Uso:
    .venv\\Scripts\\python.exe scripts\\monitorar.py
    .venv\\Scripts\\python.exe scripts\\monitorar.py --intervalo 30
    .venv\\Scripts\\python.exe scripts\\monitorar.py --sem-descoberta

E a etapa 6 sem Agendador de Tarefas: em vez de o Windows chamar o programa,
o proprio programa espera a hora da proxima rodada. Abra, deixe aberto, e ele
faz o resto. Ctrl+C encerra.

Cada volta faz a rodada completa (coleta, sinais, alertas, conferencia dos
alertas antigos) e imprime o resumo na tela. A descoberta de moedas novas nao
entra em toda rodada: o CoinGecko gratuito nao aguenta esse ritmo.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador import principal  # noqa: E402
from rastreador.config import buscar, carregar, configurar_log  # noqa: E402

log = logging.getLogger("monitorar")

LARGURA = 62


def argumentos() -> argparse.Namespace:
    analisador = argparse.ArgumentParser(
        description="Roda o rastreador em laco continuo, ate ser encerrado."
    )
    analisador.add_argument(
        "--intervalo", type=int, default=None, metavar="MIN",
        help="minutos entre uma rodada e outra (padrao: geral.intervalo_minutos)",
    )
    analisador.add_argument(
        "--descoberta-a-cada", type=int, default=None, metavar="MIN",
        help="minutos entre buscas por moedas novas (padrao: geral.descoberta_a_cada_minutos)",
    )
    analisador.add_argument(
        "--sem-descoberta", action="store_true",
        help="nunca procurar moedas novas; so os ativos ja acompanhados",
    )
    return analisador.parse_args()


def proximo_horario(agora: datetime, intervalo: int) -> datetime:
    """Proximo horario redondo: com intervalo de 15, cai em :00, :15, :30 e :45."""
    base = agora.replace(second=0, microsecond=0)
    passos = agora.minute // intervalo + 1
    return base + timedelta(minutes=passos * intervalo - agora.minute)


def dormir_ate(alvo: datetime) -> None:
    """Espera em fatias de um segundo para o Ctrl+C responder na hora."""
    while True:
        faltam = (alvo - datetime.now()).total_seconds()
        if faltam <= 0:
            return
        time.sleep(min(1.0, faltam))


def imprimir_cabecalho(rodada: int, com_descoberta: bool) -> None:
    print()
    print("=" * LARGURA)
    print(f" Rodada {rodada}  -  {datetime.now():%d/%m/%Y %H:%M:%S}"
          f"{'  (com descoberta de moedas novas)' if com_descoberta else ''}")
    print("=" * LARGURA)


def imprimir_resultado(resultado: principal.Resultado) -> None:
    print(f"Ativos avaliados........: {resultado.sinais_avaliados}")
    print(f"Alertas gravados........: {len(resultado.alertas_novos)}"
          f" (sendo {resultado.moedas_novas} de moeda nova)")
    print(f"Barrados por cooldown...: {resultado.descartados_cooldown}")
    print(f"Barrados por teto diario: {resultado.descartados_teto}")

    conf = resultado.conferencias
    if conf and sum(conf.values()):
        print(f"Alertas conferidos......: {conf.get('acerto', 0)} acertos, "
              f"{conf.get('erro', 0)} erros, {conf.get('neutro', 0)} neutros")

    if resultado.em_silencio:
        print("Telegram................: silencio noturno, guardado para depois")
    elif resultado.enviados:
        print(f"Telegram................: {resultado.enviados} enviados")

    if resultado.relatorio_semanal:
        print()
        print(resultado.relatorio_semanal)


def main() -> int:
    args = argumentos()
    config = carregar()
    configurar_log(config)

    intervalo = args.intervalo or int(buscar(config, "geral.intervalo_minutos", 15))
    intervalo = max(1, intervalo)
    espaco_descoberta = args.descoberta_a_cada or int(
        buscar(config, "geral.descoberta_a_cada_minutos", 60)
    )

    print()
    print("RASTREADOR DE MERCADO - modo continuo")
    print(f"Uma rodada a cada {intervalo} min.", end=" ")
    if args.sem_descoberta:
        print("Descoberta de moedas novas: desligada.")
    else:
        print(f"Moedas novas: a cada {espaco_descoberta} min.")
    print("Alertas em dados\\alertas.txt  |  log em logs\\rastreador.log")
    print("Ctrl+C encerra.")

    rodada = 0
    alertas_na_sessao = 0
    falhas = 0
    ultima_descoberta: datetime | None = None
    inicio = datetime.now()

    try:
        while True:
            rodada += 1
            agora = datetime.now()
            com_descoberta = not args.sem_descoberta and (
                ultima_descoberta is None
                or (agora - ultima_descoberta) >= timedelta(minutes=espaco_descoberta)
            )

            imprimir_cabecalho(rodada, com_descoberta)
            try:
                resultado = principal.rodar_uma_vez(config, com_descoberta=com_descoberta)
            except KeyboardInterrupt:
                raise
            except Exception as erro:  # a rodada falhou, mas o laco continua
                falhas += 1
                log.exception("Rodada %d falhou", rodada)
                print(f"!! A rodada falhou: {type(erro).__name__}: {erro}")
                print("   O programa continua; o detalhe esta em logs\\rastreador.log")
            else:
                alertas_na_sessao += len(resultado.alertas_novos)
                if com_descoberta:
                    ultima_descoberta = agora
                imprimir_resultado(resultado)

            alvo = proximo_horario(datetime.now(), intervalo)
            faltam = round((alvo - datetime.now()).total_seconds() / 60)
            print(f"\nProxima rodada as {alvo:%H:%M} (em {faltam} min).  Ctrl+C encerra.")
            dormir_ate(alvo)
    except KeyboardInterrupt:
        duracao = datetime.now() - inicio
        horas, resto = divmod(int(duracao.total_seconds()), 3600)
        print("\n")
        print("-" * LARGURA)
        print(f"Encerrado. {rodada} rodadas em {horas}h{resto // 60:02d}min, "
              f"{alertas_na_sessao} alertas gravados"
              f"{f', {falhas} rodadas com falha' if falhas else ''}.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
