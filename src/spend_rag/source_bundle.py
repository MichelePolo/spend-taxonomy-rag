"""Import completo del pacchetto acquisti, con provenienza e proposte pregresse separate."""

import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

from spend_rag.domain import OrderLine, TaxonomyNode
from spend_rag.repository import ConflictError, connect, serialize, timestamp
from spend_rag.xlsx import Workbook, values

HEADERS = {
    "orders": [
        "L1 – Spend Category",
        "L2 – Category Cluster",
        "L3 – Product / Service Family",
        "L4 – Purchased Product / Service",
        "Contractual Supplier",
        "ODA",
        "Original Purchase Order Description",
        "Original Short Description",
        "Original Extended Description",
        "COGE Account Description",
        "Cost Centre",
        "Original Spend Category",
        "Supplier Description / Profile",
        "PO Amount",
        "Invoiced Amount",
        "Spend Amount",
    ],
    "supplier_catalogue": [
        "Fornitore",
        "L4 – Prodotto / Servizio acquistato",
        "Descrizione dell’ordine",
    ],
    "supplier_summary": ["Fornitore", "Prodotti e servizi acquistati"],
}


def baseline_from_text(text: str) -> list[TaxonomyNode]:
    headings = re.findall(r"^(\d+)\.\s+([^\r\n]+)$", text, flags=re.MULTILINE)
    if not headings or [int(number) for number, _ in headings] != list(range(1, len(headings) + 1)):
        raise ValueError("Attese intestazioni L1 numerate, consecutive e univoche nel testo")
    labels = [label.strip() for _, label in headings]
    if len(set(labels)) != len(labels):
        raise ValueError("Categorie L1 duplicate nel testo")
    return [
        TaxonomyNode("L1-" + hashlib.sha256(label.encode()).hexdigest()[:16], 1, label)
        for label in labels
    ]


def identify(path: Path) -> dict:
    content = path.read_bytes()
    result = {"filename": path.name, "sha256": hashlib.sha256(content).hexdigest()}
    if path.suffix.lower() == ".txt":
        baseline_from_text(content.decode("utf-8-sig"))
        return {**result, "role": "baseline_text"}
    with Workbook(io.BytesIO(content)) as workbook:
        if len(workbook.sheets) != 1:
            raise ValueError("Il pacchetto richiede un foglio per workbook; nessun foglio ignorato")
        first = next(workbook.rows(workbook.sheets[0]), None)
        if not first or first[0] != 1 or any("formula" in cell for cell in first[1].values()):
            raise ValueError("Intestazioni workbook non valide")
        header = {column: value for column, value in values(first[1]).items() if value}
        for role, names in HEADERS.items():
            if header == {chr(65 + i): name for i, name in enumerate(names)}:
                return {**result, "role": role}
    raise ValueError(f"Workbook non riconosciuto: {path.name}")


def import_bundle(folder: Path, database: Path) -> dict:
    paths = sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() in (".xlsx", ".txt")
        and not path.name.startswith("~$")
    )
    sources = [(path, identify(path)) for path in paths]
    roles = Counter(info["role"] for _, info in sources)
    if roles != Counter({role: 1 for role in (*HEADERS, "baseline_text")}):
        raise ValueError("Richiesti un file ordini, due listini e un testo baseline")
    identity = hashlib.sha256(
        serialize(sorted((info["role"], info["sha256"]) for _, info in sources)).encode()
    ).hexdigest()
    text_path, text_info = next(item for item in sources if item[1]["role"] == "baseline_text")
    baseline = baseline_from_text(text_path.read_text(encoding="utf-8-sig"))
    version = "source-l1-" + text_info["sha256"]
    categories = {node.label: node.id for node in baseline}
    report = {
        "bundle_id": identity,
        "baseline_version": version,
        "l1_categories": len(baseline),
        "baseline_origin": "numbered_headings_in_source_text_not_erp_codes",
        "files": [info for _, info in sources],
        "rows": {},
        "warnings": {},
        "amount_policy": "unknown_currency_and_amount; original_N_O_P_preserved",
        "legacy_l2_l3_policy": "unvalidated_reference_only",
        "l4_policy": "original_extended_I_else_original_short_H",
        "identity_policy": "source_sha256_sheet_row_not_native_order_position",
    }
    warnings = Counter()
    suppliers = defaultdict(set)
    with connect(database) as db, db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT report FROM source_imports WHERE id=?", (identity,)
        ).fetchone()
        if existing:
            return {**json.loads(existing[0]), "inserted": 0}
        if db.execute("SELECT 1 FROM source_files LIMIT 1").fetchone():
            raise ConflictError("Pacchetto differente: usare un nuovo database per la revisione")
        payload = serialize([asdict(node) for node in sorted(baseline, key=lambda node: node.id)])
        old = db.execute("SELECT payload FROM taxonomies WHERE version=?", (version,)).fetchone()
        if old and old[0] != payload:
            raise ConflictError("Baseline già presente con contenuto differente")
        db.execute(
            "INSERT OR IGNORE INTO taxonomies VALUES (?,?,?)", (version, payload, timestamp())
        )
        for path, info in sources:
            # Verifica anche una modifica intervenuta dopo il riconoscimento degli header.
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != info["sha256"]:
                raise ConflictError("File sorgente modificato durante l'importazione")
            db.execute(
                "INSERT INTO source_files VALUES (?,?,?,?,?)",
                (
                    info["sha256"],
                    info["filename"],
                    info["role"],
                    content,
                    timestamp(),
                ),
            )
            if info["role"] == "baseline_text":
                continue
            count = 0
            with Workbook(io.BytesIO(content)) as workbook:
                sheet = workbook.sheets[0]
                for number, cells in workbook.rows(sheet):
                    raw = values(cells)
                    db.execute(
                        "INSERT INTO source_rows VALUES (?,?,?,?)",
                        (
                            info["sha256"],
                            sheet.name,
                            number,
                            serialize(cells),
                        ),
                    )
                    if number == 1:
                        continue
                    if not any(raw.values()) and not any("formula" in c for c in cells.values()):
                        warnings["blank_source_row"] += 1
                        continue
                    count += 1
                    if info["role"] != "orders":
                        continue
                    flags = []
                    if any("formula" in cell for cell in cells.values()):
                        flags.append("source_formula_preserved_not_evaluated")
                    column = "I" if raw.get("I", "").strip() else "H"
                    if column == "H":
                        flags.append("l4_short_description_fallback")
                    if any("formula" in cells.get(col, {}) for col in (column, "A", "E", "F")):
                        raise ValueError(f"Formula in campo identificativo o L4 alla riga {number}")
                    if raw.get("D") != raw.get(column):
                        flags.append("legacy_l4_differs_from_original")
                    if not raw.get("P", "").strip():
                        flags.append("missing_original_spend_amount")
                    l1_id = categories.get(raw.get("A", "").strip())
                    if l1_id is None:
                        raise ValueError(f"L1 non riconosciuto nel testo alla riga {number}")
                    if raw.get("A") != raw.get("L"):
                        flags.append("original_spend_category_differs_from_l1_label")
                    row_identity = hashlib.sha256(
                        serialize(
                            [
                                info["sha256"],
                                sheet.name,
                                number,
                            ]
                        ).encode()
                    ).hexdigest()
                    line = OrderLine(
                        raw.get("F", ""),
                        "source-" + row_identity,
                        raw.get(column, ""),
                        f"source://{info['sha256']}/{sheet.name}#row={number}",
                        supplier=raw.get("E", ""),
                        currency=None,
                    )
                    db.execute(
                        "INSERT INTO order_lines VALUES (?,?,?,?,?,?,?)",
                        (
                            line.order_id,
                            line.line_id,
                            line.description,
                            line.source_ref,
                            line.supplier,
                            None,
                            "",
                        ),
                    )
                    fingerprint = hashlib.sha256(
                        serialize(
                            [raw.get(chr(65 + i), "") for i in range(len(HEADERS["orders"]))]
                        ).encode()
                    ).hexdigest()
                    db.execute(
                        "INSERT INTO source_orders VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (
                            line.order_id,
                            line.line_id,
                            info["sha256"],
                            sheet.name,
                            number,
                            column,
                            version,
                            l1_id,
                            fingerprint,
                            serialize(flags),
                        ),
                    )
                    warnings.update(flags)
                    suppliers[re.sub(r"[\W_]", "", line.supplier.casefold())].add(line.supplier)
            report["rows"][info["role"]] = count
        if not report["rows"].get("orders"):
            raise ValueError("Nessuna riga ordine nel pacchetto")
        report["warnings"] = dict(warnings)
        report["duplicate_excess_rows_preserved"] = db.execute(
            "SELECT COUNT(*)-COUNT(DISTINCT row_fingerprint) FROM source_orders"
        ).fetchone()[0]
        report["cross_supplier_order_ids"] = db.execute(
            """SELECT COUNT(*) FROM (SELECT o.order_id FROM order_lines o
            JOIN source_orders s USING(order_id,line_id)
            GROUP BY o.order_id HAVING COUNT(DISTINCT o.supplier)>1)"""
        ).fetchone()[0]
        report["supplier_alias_candidates_not_merged"] = [
            sorted(names) for names in suppliers.values() if len(names) > 1
        ]
        report["inserted"] = report["rows"]["orders"]
        db.execute(
            "INSERT INTO source_imports VALUES (?,?,?)", (identity, serialize(report), timestamp())
        )
    return report


def source_reports(database: Path) -> list[dict]:
    with connect(database) as db:
        return [json.loads(row[0]) for row in db.execute("SELECT report FROM source_imports")]
