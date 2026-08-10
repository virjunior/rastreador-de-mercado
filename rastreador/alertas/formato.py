"""Monta o texto que vai para o Telegram.

Formatacao em HTML, que e o modo mais previsivel da API: so <b>, <i>, <code> e
<pre>, e tudo que vem do banco passa por escape antes.

O programa apenas avisa. Nenhuma mensagem daqui e recomendacao de compra ou
venda, e o rodape do alerta de moeda nova diz isso com todas as letras.
"""

from __future__ import annotations

import math
from datetime import timezone, tzinfo
from html import escape

from rastreador.coleta.descoberta import HISTORICO_MAXIMO_DIAS
from rastreador.historico import banco

SETA = {"ALTA": "\U0001F53A", "BAIXA": "\U0001F53B"}  # triangulo para cima / para baixo

ALGARISMOS = 4                # numeros significativos abaixo de 1
MENOR_EM_DECIMAL = 1e-8       # abaixo disso a forma decimal passa de 11 casas


def preco(valor: float) -> str:
    """Cripto barata precisa de mais casas: 0.0027 nao pode virar 0.00.

    Publica: o quiz do professor mostra o mesmo preco do alerta, e escrever
    isso duas vezes e como as duas implementacoes das regras - uma hora as
    duas divergem e ninguem percebe.

    Abaixo de 1 as casas saem do expoente, para dar sempre ALGARISMOS
    significativos. A versao antiga usava 8 casas fixas com rstrip("0"), que
    tinha dois defeitos: 0.50 virava "0.5" (inconsistente com as 4 casas de
    quem passa de 1) e qualquer preco menor que 1e-8 - existem, a descoberta
    varre moedas de market cap baixo - virava a string quebrada "0.", porque
    o rstrip comia os oito zeros e deixava so o ponto.
    """
    if valor >= 100:
        return f"{valor:,.2f}"
    if valor >= 1 or valor <= 0:
        return f"{valor:.4f}"
    if valor < MENOR_EM_DECIMAL:
        # 12 casas ou mais ninguem conta na tela: 1.000e-09 se le melhor
        return f"{valor:.{ALGARISMOS - 1}e}"
    casas = ALGARISMOS - 1 - math.floor(math.log10(valor))
    return f"{valor:.{casas}f}"


def _carimbo(registro: banco.AlertaGravado, fuso: tzinfo) -> str:
    """Hora local primeiro, UTC ao lado.

    A local e a que o leitor usa; a UTC e a que aparece no banco, no log e no
    CSV do placar - manter as duas a vista evita conferencia errada depois.
    """
    local = registro.momento.astimezone(fuso)
    return (f"<i>{local:%d/%m %H:%M}  //  "
            f"{registro.momento:%d/%m %H:%M} UTC  //  #{registro.id}</i>")


def alerta(registro: banco.AlertaGravado, fuso: tzinfo = timezone.utc) -> str:
    if registro.origem == "descoberta":
        return _moeda_nova(registro, fuso)
    return _sinal(registro, fuso)


def _sinal(registro: banco.AlertaGravado, fuso: tzinfo) -> str:
    seta = SETA.get(registro.direcao, "")
    forca = f" {registro.forca}" if registro.forca else ""
    linhas = [
        f"{seta} <b>{escape(registro.ativo)}</b> — {registro.direcao}{escape(forca)}",
        f"Preço: <code>{preco(registro.preco)}</code>",
    ]

    if registro.score is not None:
        regra = escape(registro.regra_principal or "—")
        linhas.append(f"Score: <code>{registro.score:+.2f}</code>  |  Regra: {regra}")

    motivos = registro.detalhes.get("motivos") or []
    if motivos:
        linhas.append("")
        linhas.extend(f"• {escape(str(motivo))}" for motivo in motivos)

    linhas.append("")
    linhas.append(_carimbo(registro, fuso))
    return "\n".join(linhas)


def _moeda_nova(registro: banco.AlertaGravado, fuso: tzinfo) -> str:
    detalhes = registro.detalhes
    nome = escape(str(detalhes.get("nome") or registro.ativo))
    variacao = detalhes.get("variacao_7d")
    risco = detalhes.get("nota_risco")

    linhas = [
        f"\U0001F195 <b>MOEDA NOVA</b> — {nome} ({escape(registro.ativo)})",
        f"Preço: <code>{preco(registro.preco)}</code>",
    ]
    if variacao is not None:
        linhas.append(f"Variação em 7 dias: <b>{float(variacao):+.0f}%</b>")
    if risco is not None:
        etiqueta = f" ({escape(registro.forca)})" if registro.forca else ""
        linhas.append(f"Risco: <b>{int(risco)}/100</b>{etiqueta}")

    dias = detalhes.get("dias_de_vida")
    if dias is not None:
        # O historico gratuito para em 365 dias: acima disso so sabemos o piso
        idade = ("mais de 1 ano" if int(dias) >= HISTORICO_MAXIMO_DIAS
                 else f"{int(dias)} dias")
        linhas.append(f"Idade: {idade}")

    fatores = detalhes.get("fatores_risco") or []
    if fatores:
        linhas.append("")
        linhas.extend(f"⚠ {escape(str(fator))}" for fator in fatores)

    linhas.append("")
    linhas.append("<i>Isto é um aviso de movimento, não recomendação de compra.</i>")
    linhas.append(_carimbo(registro, fuso))
    return "\n".join(linhas)


def placar(texto: str) -> str:
    """O placar semanal e alinhado por espacos: vai em <pre> para nao desmontar."""
    return f"<pre>{escape(texto)}</pre>"


def acumulados(quantidade: int) -> str:
    """Aviso antes de uma leva de alertas guardados.

    Nao diz o motivo de propositio: a fila enche tanto pelo silencio noturno
    quanto por o programa ter ficado desligado ou o Telegram so ter sido
    configurado agora. Dizer "durante a noite" as duas ultimas seria mentira.
    """
    if quantidade == 1:
        return "\U0001F514 <b>1 alerta</b> estava na fila:"
    return f"\U0001F514 <b>{quantidade} alertas</b> estavam na fila:"
