"""Archivio locale minimo; import atomici e idempotenti, nessuna inferenza."""

from pathlib import Path

from spend_rag.domain import OrderLine
from spend_rag.repository import ConflictError, connect


def import_lines(path: Path, lines: list[OrderLine]) -> int:
    """Una revisione con stesso ID e contenuto diverso va gestita esplicitamente in futuro."""
    with connect(path) as db:
        added = 0
        with db:
            db.execute("BEGIN IMMEDIATE")
            for line in lines:
                record = (
                    line.order_id,
                    line.line_id,
                    line.description,
                    line.source_ref,
                    line.supplier,
                    str(line.amount) if line.amount is not None else None,
                    line.currency or "",
                )
                old = db.execute(
                    "SELECT * FROM order_lines WHERE order_id=? AND line_id=?", record[:2]
                ).fetchone()
                if old is not None:
                    if tuple(old) != record:
                        raise ConflictError(
                            "Riga già presente con contenuto differente: import annullato"
                        )
                    continue
                db.execute("INSERT INTO order_lines VALUES (?,?,?,?,?,?,?)", record)
                added += 1
        return added
