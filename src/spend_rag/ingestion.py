"""Import CSV canonico: una riga per voce ordine, UTF-8, separatore virgola."""

import csv
import io
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path

from spend_rag.domain import OrderLine

REQUIRED = {"order_id", "line_id", "description", "source_ref"}
OPTIONAL = {"supplier", "amount", "currency"}


def load_csv(path: Path) -> list[OrderLine]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return read_csv(stream)


def parse_csv(text: str) -> list[OrderLine]:
    return read_csv(io.StringIO(text.removeprefix("\ufeff"), newline=""))


def read_csv(stream: Iterable[str]) -> list[OrderLine]:
    lines: list[OrderLine] = []
    identities: set[tuple[str, str]] = set()
    try:
        reader = csv.DictReader(stream, strict=True)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not REQUIRED <= set(fields):
            raise ValueError(f"Intestazioni non valide; richieste: {sorted(REQUIRED)}")
        if set(fields) - REQUIRED - OPTIONAL:
            raise ValueError("Colonne sconosciute: convertire prima nel formato canonico")
        for number, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Riga {number}: numero colonne non valido")
            try:
                amount = row.get("amount", "").strip()
                line = OrderLine(
                    order_id=row["order_id"].strip(),
                    line_id=row["line_id"].strip(),
                    description=row["description"],
                    source_ref=row["source_ref"].strip(),
                    supplier=row.get("supplier", "").strip(),
                    amount=Decimal(amount) if amount else None,
                    currency=row.get("currency", "EUR").strip() or "EUR",
                )
            except (ValueError, InvalidOperation) as exc:
                raise ValueError(f"Riga {number}: dati non validi ({exc})") from exc
            identity = (line.order_id, line.line_id)
            if identity in identities:
                raise ValueError(f"Riga {number}: identificativo riga ordine duplicato")
            identities.add(identity)
            lines.append(line)
    except csv.Error as exc:
        raise ValueError("CSV non valido") from exc
    if not lines:
        raise ValueError("CSV senza righe ordine")
    return lines
