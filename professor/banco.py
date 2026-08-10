"""Tabelas do professor, no mesmo arquivo SQLite do rastreador.

Dois programas, um banco so: o professor precisa dos alertas e das checagens
que o rastreador ja gravou - a conferencia em +1h/+24h/+7d ja sabe se o alerta
acertou, e e dela que sai o resultado do quiz.

Aqui so se ACRESCENTA tabela. O esquema do rastreador nao e tocado, e o
rastreador nunca le nada daqui.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from rastreador.historico import banco as banco_rastreador

# Chave na tabela `estado`, que ja existe. Guarda ate onde o getUpdates leu.
CHAVE_ULTIMO_UPDATE = "professor.ultimo_update_id"

# As tres respostas possiveis do quiz. "nao_sei" e resposta de verdade e conta
# como participacao, mas fica de fora da taxa de acerto do aluno.
PALPITES = ("sobe", "cai", "nao_sei")

# O que aconteceu ao tentar gravar uma resposta
GRAVADO = "gravado"
JA_RESPONDIDO = "ja_respondido"
INEXISTENTE = "inexistente"
INVALIDO = "invalido"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS palpites (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    alerta_id         INTEGER REFERENCES alertas(id) ON DELETE CASCADE,
    momento           TEXT    NOT NULL,   -- quando a pergunta foi feita (UTC)
    janela_horas      INTEGER NOT NULL DEFAULT 24,
    palpite           TEXT,               -- sobe, cai, nao_sei; NULL = sem resposta
    respondido_em     TEXT,
    mensagem_id       INTEGER,            -- para apagar os botoes depois
    resultado_enviado INTEGER NOT NULL DEFAULT 0
);

-- Uma pergunta por alerta. NULL nao colide com NULL no SQLite, entao as
-- perguntas de teste (sem alerta) podem existir varias.
CREATE UNIQUE INDEX IF NOT EXISTS idx_palpites_alerta ON palpites (alerta_id);

-- Carteira de papel: compra de mentira, taxa de verdade.
CREATE TABLE IF NOT EXISTS operacoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ativo         TEXT    NOT NULL,
    valor         REAL    NOT NULL,   -- quanto foi posto na operacao
    preco_entrada REAL    NOT NULL,
    momento       TEXT    NOT NULL,
    preco_saida   REAL,               -- NULL enquanto estiver aberta
    momento_saida TEXT,
    taxa_pct      REAL    NOT NULL    -- por lado, cobrada na entrada e na saida
);

CREATE INDEX IF NOT EXISTS idx_operacoes_abertas
    ON operacoes (preco_saida, ativo);
"""


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def aplicar_esquema(conexao: sqlite3.Connection) -> None:
    conexao.executescript(ESQUEMA)
    conexao.commit()


def conectar(config: dict) -> sqlite3.Connection:
    """Abre o mesmo banco do rastreador e acrescenta as tabelas do professor."""
    conexao = banco_rastreador.conectar(config)
    aplicar_esquema(conexao)
    return conexao


# ----------------------------------------------------------------------------
# Palpites
# ----------------------------------------------------------------------------

def abrir(
    conexao: sqlite3.Connection,
    alerta_id: int | None = None,
    momento: datetime | None = None,
    janela_horas: int = 24,
    mensagem_id: int | None = None,
) -> int:
    """Registra que a pergunta foi feita. A resposta vem depois, se vier.

    Pergunta sem resposta tambem e dado: mostra de quantas o aluno fugiu.
    """
    cursor = conexao.execute(
        """INSERT OR IGNORE INTO palpites
           (alerta_id, momento, janela_horas, mensagem_id)
           VALUES (?, ?, ?, ?)""",
        (alerta_id, (momento or _agora()).isoformat(), janela_horas, mensagem_id),
    )
    conexao.commit()
    if cursor.rowcount:
        return int(cursor.lastrowid)

    linha = conexao.execute(
        "SELECT id FROM palpites WHERE alerta_id = ?", (alerta_id,)
    ).fetchone()
    return int(linha["id"])


def anotar_mensagem(conexao: sqlite3.Connection, palpite_id: int, mensagem_id: int) -> None:
    """Guarda o id da mensagem depois que ela foi enviada de fato."""
    conexao.execute(
        "UPDATE palpites SET mensagem_id = ? WHERE id = ?", (mensagem_id, palpite_id)
    )
    conexao.commit()


def responder(
    conexao: sqlite3.Connection,
    palpite_id: int,
    palpite: str,
    momento: datetime | None = None,
) -> str:
    """Grava a resposta, e so na primeira vez.

    Reclique nao troca o palpite. E essa regra que separa estudar de reconhecer
    o padrao depois que o resultado ja apareceu - o autoengano classico de quem
    esta comecando, e o motivo de o quiz existir.
    """
    if palpite not in PALPITES:
        return INVALIDO

    linha = conexao.execute(
        "SELECT palpite FROM palpites WHERE id = ?", (palpite_id,)
    ).fetchone()
    if linha is None:
        return INEXISTENTE
    if linha["palpite"]:
        return JA_RESPONDIDO

    conexao.execute(
        "UPDATE palpites SET palpite = ?, respondido_em = ? WHERE id = ?",
        (palpite, (momento or _agora()).isoformat(), palpite_id),
    )
    conexao.commit()
    return GRAVADO


def ler(conexao: sqlite3.Connection, palpite_id: int) -> sqlite3.Row | None:
    return conexao.execute(
        "SELECT * FROM palpites WHERE id = ?", (palpite_id,)
    ).fetchone()


def alerta_do_palpite(conexao: sqlite3.Connection, palpite_id: int):
    """O alerta sobre o qual a pergunta foi feita, ou None.

    None nas perguntas de teste, que nao tem alerta nenhum por tras.
    """
    linha = conexao.execute(
        """SELECT a.* FROM alertas a
           JOIN palpites p ON p.alerta_id = a.id
           WHERE p.id = ?""",
        (palpite_id,),
    ).fetchone()
    return banco_rastreador.montar(linha) if linha else None


def pendentes_de_resultado(conexao: sqlite3.Connection) -> list[sqlite3.Row]:
    """Palpites respondidos cuja janela ja foi conferida e que ainda nao voltaram.

    A fila e a propria coluna `resultado_enviado`, igual a coluna `enviado` dos
    alertas: se o envio falhar, ou se estivermos no silencio noturno, o
    resultado simplesmente sai na volta seguinte.

    Quem nao respondeu fica de fora - devolver resultado de pergunta ignorada e
    so barulho. Pergunta de teste tambem: sem alerta, nunca havera checagem.
    """
    return conexao.execute(
        """SELECT p.id AS palpite_id, p.palpite, p.janela_horas,
                  p.momento AS perguntado_em,
                  a.id AS alerta_id, a.ativo, a.direcao, a.preco,
                  a.score, a.regra_principal, a.detalhes,
                  c.preco AS preco_depois, c.variacao_pct, c.veredito
           FROM palpites p
           JOIN alertas   a ON a.id = p.alerta_id
           JOIN checagens c ON c.alerta_id = a.id AND c.horas = p.janela_horas
           WHERE p.palpite IS NOT NULL
             AND p.resultado_enviado = 0
           ORDER BY p.momento"""
    ).fetchall()


def respondidos_conferidos(
    conexao: sqlite3.Connection,
    desde: datetime | None = None,
) -> list[sqlite3.Row]:
    """Todo palpite respondido cuja janela ja foi conferida. E disso que sai o placar."""
    condicao = "AND p.momento >= ?" if desde else ""
    parametros = (desde.isoformat(),) if desde else ()
    return conexao.execute(
        f"""SELECT p.palpite, p.janela_horas, p.momento,
                   a.ativo, a.direcao,
                   c.variacao_pct, c.veredito
            FROM palpites p
            JOIN alertas   a ON a.id = p.alerta_id
            JOIN checagens c ON c.alerta_id = a.id AND c.horas = p.janela_horas
            WHERE p.palpite IS NOT NULL {condicao}
            ORDER BY p.momento""",
        parametros,
    ).fetchall()


def marcar_resultado_enviado(conexao: sqlite3.Connection, palpite_id: int) -> None:
    conexao.execute(
        "UPDATE palpites SET resultado_enviado = 1 WHERE id = ?", (palpite_id,)
    )
    conexao.commit()


def contar(conexao: sqlite3.Connection) -> dict[str, int]:
    linha = conexao.execute(
        """SELECT COUNT(*) AS perguntas,
                  COUNT(palpite) AS respondidos
           FROM palpites"""
    ).fetchone()
    return {
        "perguntas": int(linha["perguntas"]),
        "respondidos": int(linha["respondidos"]),
    }


# ----------------------------------------------------------------------------
# Ate onde o getUpdates ja leu
# ----------------------------------------------------------------------------

def ultimo_update(conexao: sqlite3.Connection) -> int | None:
    """Sem isso, cada vez que o professor abrisse ele reprocessaria a fila.

    O Telegram guarda as atualizacoes por cerca de 24h e so as descarta quando
    alguem confirma ter lido - e a confirmacao e justamente pedir as seguintes.
    """
    valor = banco_rastreador.ler_estado(conexao, CHAVE_ULTIMO_UPDATE)
    return int(valor) if valor else None


def guardar_update(conexao: sqlite3.Connection, update_id: int) -> None:
    banco_rastreador.gravar_estado(conexao, CHAVE_ULTIMO_UPDATE, str(update_id))
