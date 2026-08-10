"""Banco SQLite com o historico de alertas e das conferencias posteriores.

Tres tabelas:
    alertas   - um registro por alerta gerado, com o preco do momento
    checagens - o preco do mesmo ativo 1h, 24h e 7 dias depois, com o veredito
    estado    - marcas do proprio programa, como a data do ultimo placar semanal

E disso que sai o placar semanal: nao e simulacao em cima do passado, e o
resultado real dos alertas que o programa de fato gerou.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from rastreador.config import RAIZ, buscar

log = logging.getLogger(__name__)

ACERTO = "acerto"
ERRO = "erro"
NEUTRO = "neutro"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS alertas (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    momento         TEXT    NOT NULL,   -- ISO 8601 em UTC
    ativo           TEXT    NOT NULL,
    origem          TEXT    NOT NULL,   -- 'sinal' ou 'descoberta'
    direcao         TEXT    NOT NULL,   -- ALTA ou BAIXA
    score           REAL,
    forca           TEXT,
    regra_principal TEXT,               -- regra que mais pesou no score
    preco           REAL    NOT NULL,
    detalhes        TEXT,               -- JSON com motivos e notas de cada regra
    enviado         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS checagens (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    alerta_id    INTEGER NOT NULL REFERENCES alertas(id) ON DELETE CASCADE,
    horas        INTEGER NOT NULL,
    momento      TEXT    NOT NULL,
    preco        REAL    NOT NULL,
    variacao_pct REAL    NOT NULL,
    veredito     TEXT    NOT NULL,      -- acerto, erro ou neutro
    UNIQUE (alerta_id, horas)
);

CREATE TABLE IF NOT EXISTS estado (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_alertas_momento ON alertas (momento);
CREATE INDEX IF NOT EXISTS idx_alertas_ativo   ON alertas (ativo, direcao, momento);
"""


@dataclass(frozen=True)
class AlertaGravado:
    id: int
    momento: datetime
    ativo: str
    origem: str
    direcao: str
    score: float | None
    preco: float
    regra_principal: str | None
    forca: str | None = None
    detalhes: dict[str, Any] = field(default_factory=dict)


def caminho_banco(config: dict) -> Path:
    relativo = buscar(config, "historico.banco", "dados/rastreador.db")
    caminho = Path(relativo)
    return caminho if caminho.is_absolute() else RAIZ / caminho


def conectar(config: dict) -> sqlite3.Connection:
    """Abre o banco, criando arquivo e tabelas se ainda nao existirem."""
    caminho = caminho_banco(config)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho)
    conexao.row_factory = sqlite3.Row
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.executescript(ESQUEMA)
    conexao.commit()
    return conexao


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _para_datetime(texto: str) -> datetime:
    momento = datetime.fromisoformat(texto)
    return momento if momento.tzinfo else momento.replace(tzinfo=timezone.utc)


# ----------------------------------------------------------------------------
# Gravacao
# ----------------------------------------------------------------------------

def registrar(
    conexao: sqlite3.Connection,
    ativo: str,
    direcao: str,
    preco: float,
    origem: str = "sinal",
    score: float | None = None,
    forca: str | None = None,
    regra_principal: str | None = None,
    detalhes: dict[str, Any] | None = None,
    momento: datetime | None = None,
) -> int:
    """Grava um alerta e devolve o id. O envio em si e marcado depois."""
    cursor = conexao.execute(
        """INSERT INTO alertas
           (momento, ativo, origem, direcao, score, forca, regra_principal, preco, detalhes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            (momento or _agora()).isoformat(),
            ativo, origem, direcao, score, forca, regra_principal, preco,
            json.dumps(detalhes or {}, ensure_ascii=False),
        ),
    )
    conexao.commit()
    return int(cursor.lastrowid)


def marcar_enviado(conexao: sqlite3.Connection, alerta_id: int) -> None:
    conexao.execute("UPDATE alertas SET enviado = 1 WHERE id = ?", (alerta_id,))
    conexao.commit()


# ----------------------------------------------------------------------------
# Consultas usadas para nao repetir alerta
# ----------------------------------------------------------------------------

def houve_alerta_recente(
    conexao: sqlite3.Connection,
    ativo: str,
    direcao: str,
    horas: float,
) -> bool:
    """Ja alertamos esse mesmo ativo, na mesma direcao, dentro do cooldown?"""
    limite = (_agora() - timedelta(hours=horas)).isoformat()
    linha = conexao.execute(
        "SELECT 1 FROM alertas WHERE ativo = ? AND direcao = ? AND momento >= ? LIMIT 1",
        (ativo, direcao, limite),
    ).fetchone()
    return linha is not None


def quantidade_nas_ultimas_horas(conexao: sqlite3.Connection, horas: float = 24) -> int:
    limite = (_agora() - timedelta(hours=horas)).isoformat()
    linha = conexao.execute(
        "SELECT COUNT(*) AS total FROM alertas WHERE momento >= ?", (limite,)
    ).fetchone()
    return int(linha["total"])


# ----------------------------------------------------------------------------
# Consultas usadas pela conferencia e pelo placar
# ----------------------------------------------------------------------------

def alertas_aguardando_checagem(
    conexao: sqlite3.Connection,
    horas: int,
) -> list[AlertaGravado]:
    """Alertas com idade suficiente para a checagem de N horas e que ainda nao a tem."""
    limite = (_agora() - timedelta(hours=horas)).isoformat()
    linhas = conexao.execute(
        """SELECT a.* FROM alertas a
           WHERE a.momento <= ?
             AND NOT EXISTS (SELECT 1 FROM checagens c
                             WHERE c.alerta_id = a.id AND c.horas = ?)
           ORDER BY a.momento""",
        (limite, horas),
    ).fetchall()
    return [montar(linha) for linha in linhas]


def nao_enviados(conexao: sqlite3.Connection) -> list[AlertaGravado]:
    """Alertas ainda nao entregues, do mais antigo para o mais novo.

    E a fila do Telegram: durante o silencio noturno nada e enviado, e os
    alertas ficam aqui ate o silencio acabar.
    """
    linhas = conexao.execute(
        "SELECT * FROM alertas WHERE enviado = 0 ORDER BY momento"
    ).fetchall()
    return [montar(linha) for linha in linhas]


def ultimos(
    conexao: sqlite3.Connection,
    quantidade: int = 5,
    origem: str | None = None,
) -> list[AlertaGravado]:
    """Os alertas mais recentes, para conferir na tela como ficaram."""
    condicao = "WHERE origem = ?" if origem else ""
    parametros = (origem, quantidade) if origem else (quantidade,)
    linhas = conexao.execute(
        f"SELECT * FROM alertas {condicao} ORDER BY momento DESC LIMIT ?", parametros
    ).fetchall()
    return [montar(linha) for linha in linhas]


def montar(linha: sqlite3.Row) -> AlertaGravado:
    """Linha do banco vira AlertaGravado. Publica: o professor tambem usa."""
    return AlertaGravado(
        id=linha["id"],
        momento=_para_datetime(linha["momento"]),
        ativo=linha["ativo"],
        origem=linha["origem"],
        direcao=linha["direcao"],
        score=linha["score"],
        preco=linha["preco"],
        regra_principal=linha["regra_principal"],
        forca=linha["forca"],
        detalhes=json.loads(linha["detalhes"] or "{}"),
    )


def gravar_checagem(
    conexao: sqlite3.Connection,
    alerta_id: int,
    horas: int,
    preco: float,
    variacao_pct: float,
    veredito: str,
) -> None:
    conexao.execute(
        """INSERT OR IGNORE INTO checagens
           (alerta_id, horas, momento, preco, variacao_pct, veredito)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (alerta_id, horas, _agora().isoformat(), preco, variacao_pct, veredito),
    )
    conexao.commit()


def resultados(
    conexao: sqlite3.Connection,
    desde: datetime | None = None,
    ate: datetime | None = None,
) -> list[sqlite3.Row]:
    """Alertas ja conferidos, com a checagem de cada janela, para montar o placar."""
    condicoes = ["1 = 1"]
    parametros: list[Any] = []
    if desde:
        condicoes.append("a.momento >= ?")
        parametros.append(desde.isoformat())
    if ate:
        condicoes.append("a.momento <= ?")
        parametros.append(ate.isoformat())

    return conexao.execute(
        f"""SELECT a.id, a.momento, a.ativo, a.origem, a.direcao, a.score,
                   a.forca, a.regra_principal, a.preco,
                   c.horas, c.variacao_pct, c.veredito
            FROM alertas a
            JOIN checagens c ON c.alerta_id = a.id
            WHERE {' AND '.join(condicoes)}
            ORDER BY a.momento, c.horas""",
        parametros,
    ).fetchall()


# ----------------------------------------------------------------------------
# Estado do proprio programa
# ----------------------------------------------------------------------------

def ler_estado(
    conexao: sqlite3.Connection,
    chave: str,
    padrao: str | None = None,
) -> str | None:
    """Le uma marca gravada pelo programa. Serve para nao repetir tarefa ja feita."""
    linha = conexao.execute(
        "SELECT valor FROM estado WHERE chave = ?", (chave,)
    ).fetchone()
    return linha["valor"] if linha else padrao


def gravar_estado(conexao: sqlite3.Connection, chave: str, valor: str) -> None:
    conexao.execute(
        "INSERT INTO estado (chave, valor) VALUES (?, ?) "
        "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (chave, valor),
    )
    conexao.commit()


def contar(conexao: sqlite3.Connection) -> dict[str, int]:
    alertas = conexao.execute("SELECT COUNT(*) AS n FROM alertas").fetchone()["n"]
    checagens = conexao.execute("SELECT COUNT(*) AS n FROM checagens").fetchone()["n"]
    return {"alertas": int(alertas), "checagens": int(checagens)}
