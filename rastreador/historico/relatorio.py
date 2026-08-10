"""Placar dos alertas: quantos acertaram, por regra, por ativo e por janela.

Gera o texto que vai para o Telegram no domingo e um CSV em relatorios/ com
uma linha por alerta conferido, para voce abrir no Excel e estudar.
"""

from __future__ import annotations

import csv
import logging
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rastreador.config import RAIZ, buscar, fuso
from rastreador.historico import banco

log = logging.getLogger(__name__)


@dataclass
class Placar:
    """Contagem de acertos de um grupo qualquer (uma regra, um ativo, uma janela)."""

    nome: str
    acertos: int = 0
    erros: int = 0
    neutros: int = 0
    variacoes: list[float] = field(default_factory=list)

    @property
    def conclusivos(self) -> int:
        return self.acertos + self.erros

    @property
    def total(self) -> int:
        return self.conclusivos + self.neutros

    @property
    def taxa_acerto(self) -> float | None:
        """Porcentagem de acerto entre os casos conclusivos (ignora os neutros)."""
        if not self.conclusivos:
            return None
        return self.acertos / self.conclusivos * 100

    @property
    def variacao_media(self) -> float:
        """Variacao media a favor do alerta: positiva em ALTA, negativa em BAIXA."""
        return sum(self.variacoes) / len(self.variacoes) if self.variacoes else 0.0

    def registrar(self, veredito: str, variacao_a_favor: float) -> None:
        if veredito == banco.ACERTO:
            self.acertos += 1
        elif veredito == banco.ERRO:
            self.erros += 1
        else:
            self.neutros += 1
        self.variacoes.append(variacao_a_favor)


def _a_favor(direcao: str, variacao_pct: float) -> float:
    """Variacao vista do ponto de vista do alerta (BAIXA que caiu vira numero positivo)."""
    return variacao_pct if direcao == "ALTA" else -variacao_pct


def apurar(
    conexao: sqlite3.Connection,
    desde: datetime | None = None,
    ate: datetime | None = None,
) -> dict[str, dict[str, Placar]]:
    """Agrupa os resultados por janela, por regra, por ativo e por direcao."""
    grupos: dict[str, dict[str, Placar]] = {
        "janela": {}, "regra": {}, "ativo": {}, "direcao": {}, "origem": {}, "geral": {},
    }

    for linha in banco.resultados(conexao, desde, ate):
        favor = _a_favor(linha["direcao"], linha["variacao_pct"])
        chaves = {
            "janela": f"{linha['horas']}h",
            "regra": linha["regra_principal"] or "(sem regra)",
            "ativo": linha["ativo"],
            "direcao": linha["direcao"],
            "origem": linha["origem"],
            "geral": "todos",
        }
        for grupo, chave in chaves.items():
            # A comparacao so faz sentido dentro da mesma janela de tempo
            if grupo not in ("janela", "geral"):
                chave = f"{chave} @ {linha['horas']}h"
            placar = grupos[grupo].setdefault(chave, Placar(chave))
            placar.registrar(linha["veredito"], favor)

    return grupos


def _linhas_placar(placares: dict[str, Placar], minimo: int = 1) -> list[str]:
    linhas = []
    ordenados = sorted(
        placares.values(),
        key=lambda p: (p.taxa_acerto is None, -(p.taxa_acerto or 0), -p.conclusivos),
    )
    for placar in ordenados:
        if placar.conclusivos < minimo:
            continue
        taxa = placar.taxa_acerto
        texto_taxa = f"{taxa:5.1f}%" if taxa is not None else "   -  "
        linhas.append(
            f"  {placar.nome:<28} {texto_taxa}  "
            f"({placar.acertos}/{placar.conclusivos})  "
            f"media {placar.variacao_media:+.2f}%"
        )
    return linhas


def texto(
    conexao: sqlite3.Connection,
    dias: int = 7,
    minimo_por_grupo: int = 3,
) -> str:
    """Relatorio em texto puro, pronto para o Telegram ou para o console."""
    ate = datetime.now(timezone.utc)
    desde = ate - timedelta(days=dias)
    grupos = apurar(conexao, desde, ate)

    total = grupos["geral"].get("todos")
    partes: list[str] = [
        f"PLACAR DOS ALERTAS - ultimos {dias} dias",
        f"({desde:%d/%m} a {ate:%d/%m/%Y})",
        "",
    ]

    if not total or not total.total:
        partes.append("Nenhum alerta conferido no periodo.")
        partes.append("")
        partes.append("Isso e esperado nas primeiras horas: a checagem de 1h so")
        partes.append("acontece uma hora depois do alerta, a de 7 dias so na semana seguinte.")
        return "\n".join(partes)

    taxa = total.taxa_acerto
    partes.append(
        f"GERAL: {taxa:.1f}% de acerto  ({total.acertos} acertos, {total.erros} erros, "
        f"{total.neutros} sem movimento relevante)"
        if taxa is not None else "GERAL: sem casos conclusivos ainda"
    )
    partes.append("")

    for titulo, chave, minimo in (
        ("POR JANELA DE TEMPO", "janela", 1),
        ("POR REGRA QUE DISPAROU", "regra", minimo_por_grupo),
        ("POR DIRECAO", "direcao", minimo_por_grupo),
        ("POR ORIGEM", "origem", minimo_por_grupo),
    ):
        linhas = _linhas_placar(grupos[chave], minimo)
        if linhas:
            partes.append(titulo)
            partes.extend(linhas)
            partes.append("")

    melhores = _linhas_placar(grupos["ativo"], minimo_por_grupo)
    if melhores:
        partes.append("MELHORES ATIVOS")
        partes.extend(melhores[:5])
        if len(melhores) > 5:
            partes.append("PIORES ATIVOS")
            partes.extend(melhores[-3:])
        partes.append("")

    partes.append("Leitura: taxa de acerto abaixo de 50% significa que a regra estaria")
    partes.append("errando mais do que acertando - candidata a ter o peso reduzido.")
    return "\n".join(partes)


def gerar_csv(
    conexao: sqlite3.Connection,
    config: dict,
    dias: int = 7,
) -> Path | None:
    """Uma linha por alerta conferido, para abrir no Excel."""
    ate = datetime.now(timezone.utc)
    desde = ate - timedelta(days=dias)
    linhas = banco.resultados(conexao, desde, ate)
    if not linhas:
        return None

    pasta_relativa = buscar(config, "historico.relatorio_semanal.pasta_csv", "relatorios")
    pasta = RAIZ / pasta_relativa
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / f"placar_{ate:%Y-%m-%d}.csv"

    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.writer(arquivo, delimiter=";")
        escritor.writerow([
            "momento", "ativo", "origem", "direcao", "score", "forca",
            "regra_principal", "preco_no_alerta", "janela_horas",
            "variacao_pct", "veredito",
        ])
        for linha in linhas:
            escritor.writerow([
                linha["momento"], linha["ativo"], linha["origem"], linha["direcao"],
                linha["score"], linha["forca"], linha["regra_principal"],
                linha["preco"], linha["horas"],
                f"{linha['variacao_pct']:.4f}".replace(".", ","),
                linha["veredito"],
            ])

    log.info("Relatorio gravado em %s", caminho)
    return caminho


CHAVE_ULTIMO_PLACAR = "ultimo_placar_semanal"

DIAS_DA_SEMANA = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3,
                  "sexta": 4, "sabado": 5, "domingo": 6}


def horario_alvo(config: dict, agora: datetime) -> datetime:
    """Ultima vez que o dia e a hora configurados ja passaram, devolvido em UTC.

    Ex.: com "domingo 18:00", numa terca devolve o domingo anterior as 18h.
    E esse instante que vira a marca no banco: enquanto a marca for anterior a
    ele, o placar da semana ainda nao saiu.
    """
    local = agora.astimezone(fuso(config))
    dia_alvo = DIAS_DA_SEMANA.get(
        str(buscar(config, "historico.relatorio_semanal.dia", "domingo")).lower(), 6
    )
    hora, _, minuto = str(
        buscar(config, "historico.relatorio_semanal.hora", "18:00")
    ).partition(":")

    recuo = (local.weekday() - dia_alvo) % 7
    alvo = (local - timedelta(days=recuo)).replace(
        hour=int(hora), minute=int(minuto or 0), second=0, microsecond=0
    )
    if alvo > local:  # o dia certo, mas a hora ainda nao chegou: vale a semana passada
        alvo -= timedelta(days=7)
    return alvo.astimezone(timezone.utc)


def deve_gerar_placar(conexao: sqlite3.Connection, config: dict, agora: datetime) -> bool:
    """O placar desta semana ainda nao saiu?

    Nao exige que o programa esteja ligado na hora marcada: se o computador
    estava desligado no domingo as 18h, o placar sai na primeira rodada depois
    disso. Na primeira execucao de todas, sai de imediato.
    """
    if not buscar(config, "historico.relatorio_semanal.ativo", False):
        return False

    alvo = horario_alvo(config, agora)
    ultimo = banco.ler_estado(conexao, CHAVE_ULTIMO_PLACAR)
    if not ultimo:
        return True
    return datetime.fromisoformat(ultimo) < alvo


def marcar_placar_gerado(
    conexao: sqlite3.Connection,
    config: dict,
    agora: datetime,
) -> None:
    """Anota que o placar desta semana ja saiu, para nao repetir a cada rodada."""
    banco.gravar_estado(
        conexao, CHAVE_ULTIMO_PLACAR, horario_alvo(config, agora).isoformat()
    )
