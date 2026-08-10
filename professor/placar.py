"""O placar do aluno, medido com o mesmo rigor que o do programa.

Duas coisas aqui contrariam o desenho original de aprender/README.md, de
proposito:

1. **A referencia nao e 50%.** O README propunha "Cara ou coroa: 50%", mas foi
   exatamente essa comparacao que produziu a conclusao falsa de 09/08 ("sinais
   de BAIXA sao melhores que ALTA"). BAIXA so parecia melhor porque o mercado
   caiu no periodo. A referencia honesta e **quantas vezes o preco subiu de
   fato** nas janelas medidas.

2. **A margem de erro aparece sempre.** Com 10 palpites, uma diferenca de 20
   pontos e ruido. Mostrar 60% x 50% sem dizer isso seria o mesmo tipo de
   mentira que a faixa neutra existe para evitar.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import sqrt

from professor import banco, devolutiva
from rastreador.config import buscar
from rastreador.historico import banco as banco_rastreador
from rastreador.historico import conferencia

log = logging.getLogger(__name__)

CHAVE_ULTIMO_PLACAR = "professor.ultimo_placar"

# Abaixo disso o placar nao diz nada, e o texto avisa com todas as letras.
MINIMO_PARA_SIGNIFICAR = 30


@dataclass
class Contagem:
    acertos: int = 0
    erros: int = 0
    neutros: int = 0
    passou: int = 0

    @property
    def conclusivos(self) -> int:
        return self.acertos + self.erros

    @property
    def taxa(self) -> float | None:
        if not self.conclusivos:
            return None
        return self.acertos / self.conclusivos * 100

    def registrar(self, veredito: str) -> None:
        if veredito == banco_rastreador.ACERTO:
            self.acertos += 1
        elif veredito == banco_rastreador.ERRO:
            self.erros += 1
        elif veredito == devolutiva.PASSOU:
            self.passou += 1
        else:
            self.neutros += 1


@dataclass
class Apuracao:
    aluno: Contagem
    programa: Contagem
    subidas: int = 0            # quantas vezes o preco subiu, entre os conclusivos
    conclusivos_mercado: int = 0
    respondidos: int = 0

    @property
    def base_do_mercado(self) -> float | None:
        """Quanto acertaria quem respondesse "sobe" em tudo.

        E esta a linha a bater, nao os 50% da moeda: num periodo de queda,
        50% de acerto ja seria pior que apostar sempre na baixa.
        """
        if not self.conclusivos_mercado:
            return None
        return self.subidas / self.conclusivos_mercado * 100

    def vantagem(self, contagem: Contagem) -> float | None:
        """Quantos pontos acima (ou abaixo) da base do mercado.

        E este numero que importa, nao a taxa crua. Acertar 55% num periodo em
        que o preco subiu 55% das vezes e nao ter acertado nada: bastava
        responder "sobe" sempre.
        """
        base, taxa = self.base_do_mercado, contagem.taxa
        if base is None or taxa is None:
            return None
        return taxa - base

    @property
    def margem_pp(self) -> float | None:
        """Margem de erro grosseira, em pontos percentuais.

        1,96 x raiz(0,25/n): o pior caso de uma proporcao. Serve para o texto
        dizer, em numero, o quanto ainda pode ser sorte.
        """
        if not self.aluno.conclusivos:
            return None
        return 1.96 * sqrt(0.25 / self.aluno.conclusivos) * 100


def apurar(
    conexao: sqlite3.Connection,
    config: dict,
    desde: datetime | None = None,
) -> Apuracao:
    """Percorre os palpites conferidos e conta os tres lados."""
    apuracao = Apuracao(aluno=Contagem(), programa=Contagem())

    for linha in banco.respondidos_conferidos(conexao, desde):
        janela = int(linha["janela_horas"])
        faixa = conferencia.faixa_neutra(config, janela)
        variacao = float(linha["variacao_pct"])

        apuracao.respondidos += 1
        apuracao.aluno.registrar(devolutiva.julgar_aluno(linha["palpite"], variacao, faixa))
        apuracao.programa.registrar(linha["veredito"])

        # A base do mercado sai das mesmas janelas que o aluno respondeu -
        # comparar com outro conjunto seria comparar periodos diferentes.
        if abs(variacao) >= faixa:
            apuracao.conclusivos_mercado += 1
            if variacao > 0:
                apuracao.subidas += 1

    return apuracao


def _linha(nome: str, taxa: float | None, contagem: Contagem | None = None) -> str:
    if taxa is None:
        return f"{nome:<10}   —"
    detalhe = f"  ({contagem.acertos} de {contagem.conclusivos})" if contagem else ""
    return f"{nome:<10} {taxa:5.1f}%{detalhe}"


def texto(conexao: sqlite3.Connection, config: dict, dias: int | None = None) -> str:
    """O placar em texto puro. Vai dentro de <pre> para a tabela nao desmontar."""
    desde = datetime.now(timezone.utc) - timedelta(days=dias) if dias else None
    apuracao = apurar(conexao, config, desde)

    periodo = f"ultimos {dias} dias" if dias else "desde o comeco"
    partes = [f"SEU PLACAR - {periodo}", ""]

    if not apuracao.respondidos:
        partes += [
            "Nenhum palpite conferido ainda.",
            "",
            "E o esperado no comeco: a conferencia de 24h so acontece",
            "um dia depois da pergunta.",
        ]
        return "\n".join(partes)

    aluno, programa = apuracao.aluno, apuracao.programa
    partes += [
        f"Respondidos: {apuracao.respondidos}"
        f"  ({aluno.passou} passou, {aluno.neutros} sem movimento)",
        "",
        _linha("Voce", aluno.taxa, aluno),
        _linha("Programa", programa.taxa, programa),
        _linha("Mercado", apuracao.base_do_mercado),
        "",
    ]

    base = apuracao.base_do_mercado
    vantagem = apuracao.vantagem(aluno)
    margem = apuracao.margem_pp

    if base is not None and vantagem is not None:
        # A taxa crua engana: acertar 55% quando o preco subiu 55% das vezes e
        # nao ter acertado nada - bastava responder "sobe" sempre.
        partes += [
            f"Sua vantagem sobre o mercado: {vantagem:+.1f} pontos",
            f"A do programa:                {apuracao.vantagem(programa):+.1f} pontos",
            "",
            "'Mercado' e quanto acertaria quem respondesse 'sobe'",
            f"em tudo: o preco subiu em {base:.0f}% das janelas medidas.",
            "E essa a linha a bater, nao os 50% da moeda.",
            "",
        ]

    if margem is not None:
        partes.append(
            f"Com {aluno.conclusivos} casos, a margem e de mais ou menos "
            f"{margem:.0f} pontos."
        )
        if vantagem is not None and abs(vantagem) < margem:
            partes += [
                "Isso e maior que a sua vantagem, entao ela ainda",
                "pode ser sorte.",
            ]
        elif vantagem is not None:
            partes += [
                "Sua vantagem ja passou da margem - comeca a ser",
                "sinal de alguma coisa, mas siga desconfiando.",
            ]
        if aluno.conclusivos < MINIMO_PARA_SIGNIFICAR:
            partes += [
                "",
                f"Abaixo de {MINIMO_PARA_SIGNIFICAR} respostas nada aqui significa",
                "grande coisa. Continue respondendo.",
            ]

    return "\n".join(partes)


# ----------------------------------------------------------------------------
# Envio semanal
# ----------------------------------------------------------------------------

def deve_enviar(conexao: sqlite3.Connection, config: dict, agora: datetime) -> bool:
    """Mesmo dia e hora do placar do rastreador, com marca propria.

    Marca separada de proposito: os dois programas podem estar ligados ou
    desligados de forma independente, e um nao pode consumir a vez do outro.
    """
    if not buscar(config, "professor.ativo", True):
        return False
    if not buscar(config, "professor.placar.ativo", True):
        return False

    from rastreador.historico import relatorio

    alvo = relatorio.horario_alvo(config, agora)
    ultimo = banco_rastreador.ler_estado(conexao, CHAVE_ULTIMO_PLACAR)
    if not ultimo:
        return True
    return datetime.fromisoformat(ultimo) < alvo


def marcar_enviado(conexao: sqlite3.Connection, config: dict, agora: datetime) -> None:
    from rastreador.historico import relatorio

    banco_rastreador.gravar_estado(
        conexao, CHAVE_ULTIMO_PLACAR, relatorio.horario_alvo(config, agora).isoformat()
    )
