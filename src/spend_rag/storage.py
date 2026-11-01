"""Archivio locale minimo; import atomici e idempotenti, nessuna inferenza."""

import sqlite3
from contextlib import closing
from pathlib import Path

from spend_rag.domain import OrderLine

SCHEMA = """
CREATE TABLE IF NOT EXISTS order_lines (
    order_id TEXT NOT NULL,
    line_id TEXT NOT NULL,
    description TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    supplier TEXT NOT NULL,
    amount TEXT,
    currency TEXT NOT NULL,
    PRIMARY KEY (order_id, line_id)
);
PRAGMA user_version = 1;
"""


def import_lines(path: Path, lines: list[OrderLine]) -> int:
    """Una revisione con stesso ID e contenuto diverso va gestita esplicitamente in futuro."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise ValueError("Versione database non supportata")
        db.executescript(SCHEMA)
        added = 0
        with db:
            for line in lines:
                record = (
                    line.order_id,
                    line.line_id,
                    line.description,
                    line.source_ref,
                    line.supplier,
                    str(line.amount) if line.amount is not None else None,
                    line.currency,
                )
                old = db.execute(
                    "SELECT * FROM order_lines WHERE order_id=? AND line_id=?", record[:2]
                ).fetchone()
                if old is not None:
                    if old != record:
                        raise ValueError(
                            "Riga già presente con contenuto differente: import annullato"
                        )
                    continue
                db.execute("INSERT INTO order_lines VALUES (?,?,?,?,?,?,?)", record)
                added += 1
        return added
