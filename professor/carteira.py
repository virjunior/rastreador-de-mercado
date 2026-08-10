"""Carteira de papel: comprar de mentira para aprender de verdade.

O palpite mede se voce le a direcao. A carteira mede se voce **ganha dinheiro** -
que e outra coisa, e e a licao central deste projeto: as regras do rastreador
acertam a direcao mais vezes desde 09/08 e perdem mais dinheiro do que antes.

Duas armadilhas, as duas listadas em aprender/README.md antes de uma linha ser
escrita:

1. **A taxa e cobrada.** 0,05% na entrada e 0,05% na saida. Sem isso a carteira
   mostraria lucro onde a conta real da prejuizo - exatamente o erro que separa
   "acertou 52%" de "perdeu dinheiro" no backtest.

2. **Carteira de papel da confianca falsa.** Nao tem frio na barriga e o preco
   obtido e sempre o ideal. Muita gente vai bem no simulado e mal no real por
   isso. O aviso aparece quando a carteira esta GANHANDO, que e quando a
   confianca falsa se forma - nao no fim de toda mensagem, onde viraria paisagem.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape

from rastreador.alertas import formato
from rastreador.config import buscar

log = logging.getLogger(__name__)


class ErroDaCarteira(Exception):
    """Pedido que nao da para atender, com o motivo ja em portugues."""


@dataclass(frozen=True)
class Posicao:
    id: int
    ativo: str
    valor: float
    preco_entrada: float
    momento: datetime
    taxa_pct: float

    def resultado(self, preco_agora: float) -> tuple[float, float]:
        """Devolve (variacao bruta em %, resultado liquido em dinheiro).

        O liquido ja desconta as duas pontas da taxa: a que foi paga na compra
        e a que sera paga na venda.
        """
        variacao = (preco_agora / self.preco_entrada - 1) * 100
        bruto = self.valor * variacao / 100
        return variacao, bruto - self.valor * self.taxa_pct / 100 * 2


def _config(config: dict) -> tuple[float, float, str]:
    return (
        float(buscar(config, "professor.carteira.saldo_inicial", 1000.0)),
        float(buscar(config, "professor.carteira.taxa_pct", 0.05)),
        str(buscar(config, "professor.carteira.simbolo_moeda", "$")),
    )


def _dinheiro(valor: float, simbolo: str) -> str:
    """Mesmo formato de numero que formato.preco usa nos alertas: 1,234.56.

    Nao inventar separador proprio aqui - duas convencoes na mesma conversa
    fazem o leitor duvidar de qual numero esta lendo.
    """
    return f"{simbolo} {valor:,.2f}"


# ----------------------------------------------------------------------------
# Leitura
# ----------------------------------------------------------------------------

def abertas(conexao: sqlite3.Connection) -> list[Posicao]:
    linhas = conexao.execute(
        "SELECT * FROM operacoes WHERE preco_saida IS NULL ORDER BY momento"
    ).fetchall()
    return [_montar(linha) for linha in linhas]


def _montar(linha: sqlite3.Row) -> Posicao:
    momento = datetime.fromisoformat(linha["momento"])
    return Posicao(
        id=linha["id"], ativo=linha["ativo"], valor=linha["valor"],
        preco_entrada=linha["preco_entrada"],
        momento=momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc),
        taxa_pct=linha["taxa_pct"],
    )


def posicao_de(conexao: sqlite3.Connection, ativo: str) -> Posicao | None:
    linha = conexao.execute(
        "SELECT * FROM operacoes WHERE ativo = ? AND preco_saida IS NULL LIMIT 1",
        (ativo,),
    ).fetchone()
    return _montar(linha) if linha else None


def saldo(conexao: sqlite3.Connection, config: dict) -> float:
    """Dinheiro livre: o inicial, menos o que esta aplicado, mais o que voltou."""
    inicial, _, _ = _config(config)
    linha = conexao.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN preco_saida IS NULL THEN valor ELSE 0 END), 0) AS aplicado,
             COALESCE(SUM(CASE WHEN preco_saida IS NOT NULL
                               THEN valor * (preco_saida / preco_entrada)
                                    - valor * taxa_pct / 100 * 2
                               ELSE 0 END), 0) AS devolvido,
             COALESCE(SUM(CASE WHEN preco_saida IS NOT NULL THEN valor ELSE 0 END), 0) AS retirado
           FROM operacoes"""
    ).fetchone()
    return inicial - float(linha["aplicado"]) - float(linha["retirado"]) + float(linha["devolvido"])


def fechadas(conexao: sqlite3.Connection) -> list[sqlite3.Row]:
    return conexao.execute(
        "SELECT * FROM operacoes WHERE preco_saida IS NOT NULL ORDER BY momento_saida"
    ).fetchall()


# ----------------------------------------------------------------------------
# Comprar e vender
# ----------------------------------------------------------------------------

def comprar(
    conexao: sqlite3.Connection,
    config: dict,
    ativo: str,
    valor: float,
    preco: float,
    momento: datetime | None = None,
) -> Posicao:
    """Abre uma posicao. Estoura ErroDaCarteira com o motivo em portugues."""
    inicial, taxa, simbolo = _config(config)

    if valor <= 0:
        raise ErroDaCarteira("O valor precisa ser maior que zero.")
    if posicao_de(conexao, ativo):
        raise ErroDaCarteira(
            f"Você já tem {escape(ativo)} na carteira. Venda antes de comprar de novo."
        )

    livre = saldo(conexao, config)
    if valor > livre:
        raise ErroDaCarteira(
            f"Você tem {_dinheiro(livre, simbolo)} livres e pediu "
            f"{_dinheiro(valor, simbolo)}."
        )

    momento = momento or datetime.now(timezone.utc)
    cursor = conexao.execute(
        """INSERT INTO operacoes (ativo, valor, preco_entrada, momento, taxa_pct)
           VALUES (?, ?, ?, ?, ?)""",
        (ativo, valor, preco, momento.isoformat(), taxa),
    )
    conexao.commit()
    log.info("Carteira: comprou %s de %s a %s", valor, ativo, preco)
    return Posicao(int(cursor.lastrowid), ativo, valor, preco, momento, taxa)


def vender(
    conexao: sqlite3.Connection,
    config: dict,
    ativo: str,
    preco: float,
    momento: datetime | None = None,
) -> tuple[Posicao, float, float]:
    """Fecha a posicao e devolve (posicao, variacao bruta %, resultado liquido)."""
    posicao = posicao_de(conexao, ativo)
    if posicao is None:
        raise ErroDaCarteira(f"Você não tem {escape(ativo)} na carteira.")

    momento = momento or datetime.now(timezone.utc)
    conexao.execute(
        "UPDATE operacoes SET preco_saida = ?, momento_saida = ? WHERE id = ?",
        (preco, momento.isoformat(), posicao.id),
    )
    conexao.commit()

    variacao, liquido = posicao.resultado(preco)
    log.info("Carteira: vendeu %s a %s (%.2f%%)", ativo, preco, variacao)
    return posicao, variacao, liquido


# ----------------------------------------------------------------------------
# Textos
# ----------------------------------------------------------------------------

AVISO_CONFIANCA = (
    "\U0001F9CA <i>Lembrete: isto é dinheiro de mentira. Não tem o frio na "
    "barriga de perder o de verdade, e o preço que você obtém aqui é sempre o "
    "ideal — na prática você compra um pouco mais caro e vende um pouco mais "
    "barato. Ir bem no simulado e mal no real é o caminho mais comum que "
    "existe.</i>"
)


def texto_compra(posicao: Posicao, config: dict, livre: float) -> str:
    _, taxa, simbolo = _config(config)
    custo_taxa = posicao.valor * taxa / 100
    return "\n".join([
        f"\U0001F7E2 <b>Comprado</b> — {escape(posicao.ativo)}",
        "",
        f"Valor:  {_dinheiro(posicao.valor, simbolo)}",
        f"Preço:  <code>{formato.preco(posicao.preco_entrada)}</code>",
        f"Taxa:   {_dinheiro(custo_taxa, simbolo)} ({taxa}%)",
        "",
        f"Sobra livre: {_dinheiro(livre, simbolo)}",
        "",
        f"<i>Para empatar, o preço precisa subir {taxa * 2:.2f}% — só para "
        "cobrir a taxa das duas pontas. Antes disso, acertar a direção ainda "
        "é prejuízo.</i>",
    ])


def texto_venda(
    posicao: Posicao,
    variacao: float,
    liquido: float,
    config: dict,
    preco_saida: float,
) -> str:
    _, taxa, simbolo = _config(config)
    ganhou = liquido > 0
    bola = "\U0001F535" if ganhou else "\U0001F534"
    linhas = [
        f"{bola} <b>Vendido</b> — {escape(posicao.ativo)}",
        "",
        f"Entrou a: <code>{formato.preco(posicao.preco_entrada)}</code>",
        f"Saiu a:   <code>{formato.preco(preco_saida)}</code>",
        f"Variação: <b>{variacao:+.2f}%</b>",
        "",
        f"Resultado: <b>{_dinheiro(liquido, simbolo)}</b>  (já sem a taxa)",
    ]

    bruto = posicao.valor * variacao / 100
    custo = posicao.valor * taxa / 100 * 2
    if bruto > 0 and liquido <= 0:
        linhas += [
            "",
            "⚠ <b>O preço subiu e você perdeu dinheiro.</b> O ganho de "
            f"{_dinheiro(bruto, simbolo)} não cobriu {_dinheiro(custo, simbolo)} "
            "de taxa. É assim que uma sequência de acertos pequenos vira "
            "prejuízo — foi exatamente o que o backtest deste programa mediu.",
        ]
    elif ganhou:
        linhas += ["", AVISO_CONFIANCA]

    return "\n".join(linhas)


def texto_carteira(
    conexao: sqlite3.Connection,
    config: dict,
    precos: dict[str, float],
) -> str:
    """A carteira agora. `precos` traz a cotacao de cada ativo aberto."""
    inicial, _, simbolo = _config(config)
    livre = saldo(conexao, config)
    posicoes = abertas(conexao)

    linhas = ["\U0001F4BC <b>Sua carteira de papel</b>", ""]

    if not posicoes:
        linhas += [
            f"Sem posição aberta. Livre: <b>{_dinheiro(livre, simbolo)}</b>",
            "",
            "<code>/comprar 200 TRX</code> abre uma.",
        ]
        historico = fechadas(conexao)
        if historico:
            total = sum(
                float(l["valor"]) * (float(l["preco_saida"]) / float(l["preco_entrada"]) - 1)
                - float(l["valor"]) * float(l["taxa_pct"]) / 100 * 2
                for l in historico
            )
            linhas += [
                "",
                f"Fechadas: {len(historico)}  |  resultado acumulado "
                f"<b>{_dinheiro(total, simbolo)}</b>",
            ]
        return "\n".join(linhas)

    aplicado = 0.0
    resultado_total = 0.0
    for posicao in posicoes:
        preco = precos.get(posicao.ativo)
        aplicado += posicao.valor
        if preco is None:
            linhas.append(
                f"• <b>{escape(posicao.ativo)}</b>  "
                f"{_dinheiro(posicao.valor, simbolo)}  <i>(sem cotação agora)</i>"
            )
            continue
        variacao, liquido = posicao.resultado(preco)
        resultado_total += liquido
        linhas.append(
            f"• <b>{escape(posicao.ativo)}</b>  "
            f"{_dinheiro(posicao.valor, simbolo)}  →  "
            f"<b>{variacao:+.2f}%</b>  ({_dinheiro(liquido, simbolo)})"
        )

    linhas += [
        "",
        f"Aplicado: {_dinheiro(aplicado, simbolo)}",
        f"Livre:    {_dinheiro(livre, simbolo)}",
        f"Em aberto: <b>{_dinheiro(resultado_total, simbolo)}</b>  (já sem a taxa)",
        "",
        f"Começou com {_dinheiro(inicial, simbolo)}.",
    ]

    # O aviso sai quando esta ganhando: e ai que a confianca falsa se forma
    if resultado_total > 0:
        linhas += ["", AVISO_CONFIANCA]

    return "\n".join(linhas)
