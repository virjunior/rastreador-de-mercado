"""Texto do RSI, nota de risco da descoberta e faixa neutra por janela.

Os numeros esperados aqui saem do backtest de 09/08/2026 e dos cinco casos
reais que chegaram no Telegram naquele dia. Ver CLAUDE.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rastreador import regras  # noqa: E402
from rastreador.coleta import descoberta  # noqa: E402
from rastreador.historico import conferencia  # noqa: E402
from testes.ajuda import checar, preparar_saida, resultado, titulo  # noqa: E402

CONF_RSI = {"sobrevendido": 30, "sobrecomprado": 70}


class LeituraFalsa:
    def __init__(self, rsi):
        self.rsi = rsi


def texto_rsi(valor: float) -> str:
    return regras._nota_rsi(LeituraFalsa(valor), CONF_RSI)[1]


def nota_rsi(valor: float) -> float:
    return regras._nota_rsi(LeituraFalsa(valor), CONF_RSI)[0]


def testar_rsi() -> None:
    titulo("texto do RSI: descrever sem exagerar")
    checar("54 e neutro", "neutro" in texto_rsi(54))
    checar("54 nao fala em zona cara", "zona cara" not in texto_rsi(54))
    checar("69,6 aparece como 69.6, nao arredondado para 70",
           "69.6" in texto_rsi(69.6))
    checar("69,6 e 'quase na zona cara'", "quase na zona cara" in texto_rsi(69.6))
    checar("70 e sobrecomprado", "sobrecomprado" in texto_rsi(70))
    checar("30 e sobrevendido", "sobrevendido" in texto_rsi(30))
    checar("38 e inclinado, nao 'caminhando'",
           "inclinado para o lado barato" in texto_rsi(38))

    titulo("as notas do RSI nao mudaram junto com o texto")
    checar("45 vale +0.25", nota_rsi(45), 0.25)
    checar("54 vale -0.20", nota_rsi(54), -0.2)
    checar("22 vale +1.0", nota_rsi(22), 1.0)
    checar("78 vale -1.0", nota_rsi(78), -1.0)


def testar_volatilidade() -> None:
    titulo("escala de risco da volatilidade")
    checar("+100% em 7 dias vale meia nota",
           abs(descoberta._risco_volatilidade(100) - 0.5) < 0.02)
    checar("+1000% vale a nota cheia", descoberta._risco_volatilidade(1000) >= 0.99)
    checar("+1075% nao passa de 1", descoberta._risco_volatilidade(1075) <= 1.0)
    checar("+200% pontua mais que +100%",
           descoberta._risco_volatilidade(200) > descoberta._risco_volatilidade(100))
    checar("moeda parada nao pontua", descoberta._risco_volatilidade(0), 0.0)
    checar("queda violenta pontua igual a alta",
           descoberta._risco_volatilidade(-400), descoberta._risco_volatilidade(400))


def testar_piso_de_risco() -> None:
    titulo("piso: quem disparou de preco nao pode sair como 'risco baixo'")
    # Os cinco casos reais de 09/08/2026, todos rotulados risco baixo ou medio
    # antes da correcao. market_cap, volume, dias, exchanges, variacao_7d.
    casos = [
        ("Tutorial (TUT), +1075%", 220e6, 40e6, 364, 25, 1075.0),
        ("SkyAI, +235%", 97.9e6, 20e6, 364, 20, 235.0),
        ("Biconomy, +215%", 47.2e6, 10e6, 364, 20, 215.0),
        ("Cysic, +284%", 300e6, 60e6, 241, 25, 284.0),
        ("Cash Cat, +202%", 132.8e6, 25e6, 40, 15, 202.0),
    ]
    for nome, cap, vol, dias, exchanges, variacao in casos:
        nota, _ = descoberta.calcular_risco(cap, vol, dias, exchanges, variacao, {})
        checar(f"{nome} e risco alto", nota >= 60)

    nota_100, _ = descoberta.calcular_risco(400e6, 60e6, 364, 25, 100.0, {})
    checar("subida de 100% ainda nao dispara o piso", nota_100 < 60)

    nota_queda, _ = descoberta.calcular_risco(400e6, 60e6, 364, 25, -200.0, {})
    checar("queda de 200% tambem dispara o piso", nota_queda >= 60)

    nota_calma, fatores = descoberta.calcular_risco(400e6, 60e6, 364, 25, 15.0, {})
    checar("moeda calma continua com nota baixa", nota_calma < 30)
    checar("moeda calma nao ganha aviso de topo",
           any("topo" in f for f in fatores), False)


def testar_faixa_neutra() -> None:
    titulo("faixa neutra por janela")
    config = {"historico": {"faixa_neutra_pct": {1: 0.4, 24: 2.0, 168: 6.0}}}
    checar("1h usa 0,4%", conferencia.faixa_neutra(config, 1), 0.4)
    checar("24h usa 2%", conferencia.faixa_neutra(config, 24), 2.0)
    checar("7d usa 6%", conferencia.faixa_neutra(config, 168), 6.0)
    checar("janela desconhecida cai no padrao",
           conferencia.faixa_neutra(config, 999), 1.0)

    antigo = {"historico": {"faixa_neutra_pct": 1.0}}
    checar("config antigo com numero unico continua funcionando",
           conferencia.faixa_neutra(antigo, 1), 1.0)

    titulo("julgar acerto e erro")
    checar("ALTA que subiu acima da faixa e acerto",
           conferencia.julgar("ALTA", 2.0, 0.4), "acerto")
    checar("ALTA que caiu e erro", conferencia.julgar("ALTA", -2.0, 0.4), "erro")
    checar("BAIXA que caiu e acerto", conferencia.julgar("BAIXA", -2.0, 0.4), "acerto")
    checar("movimento dentro da faixa e neutro",
           conferencia.julgar("ALTA", 0.2, 0.4), "neutro")


def main() -> int:
    preparar_saida()
    testar_rsi()
    testar_volatilidade()
    testar_piso_de_risco()
    testar_faixa_neutra()
    return resultado()


if __name__ == "__main__":
    raise SystemExit(main())
