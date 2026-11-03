"""SQLite: cataloghi immutabili, proposte e revisioni auditabili."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from spend_rag.domain import Assignment, OrderLine, TaxonomyNode, validate_taxonomy

SCHEMA = """
CREATE TABLE IF NOT EXISTS order_lines (
    order_id TEXT NOT NULL, line_id TEXT NOT NULL, description TEXT NOT NULL,
    source_ref TEXT NOT NULL, supplier TEXT NOT NULL, amount TEXT, currency TEXT NOT NULL,
    PRIMARY KEY (order_id, line_id)
);
CREATE TABLE IF NOT EXISTS taxonomies (
    version TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vector_cache (
    cache_key TEXT PRIMARY KEY, manifest TEXT NOT NULL, dimensions INTEGER NOT NULL,
    vector BLOB NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, baseline_version TEXT NOT NULL REFERENCES taxonomies(version),
    manifest TEXT NOT NULL, nodes TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
    run_id TEXT NOT NULL REFERENCES runs(id), order_id TEXT NOT NULL, line_id TEXT NOT NULL,
    payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, order_id, line_id),
    FOREIGN KEY (order_id, line_id) REFERENCES order_lines(order_id, line_id)
);
CREATE TABLE IF NOT EXISTS review_events (
    id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
    order_id TEXT NOT NULL, line_id TEXT NOT NULL, reviewer TEXT NOT NULL,
    reason TEXT NOT NULL, before_payload TEXT NOT NULL, after_payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS node_events (
    id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
    payload TEXT NOT NULL, reviewer TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_files (
    sha256 TEXT PRIMARY KEY, filename TEXT NOT NULL, role TEXT NOT NULL UNIQUE,
    content BLOB NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_rows (
    file_sha256 TEXT NOT NULL REFERENCES source_files(sha256), sheet TEXT NOT NULL,
    row_number INTEGER NOT NULL, cells TEXT NOT NULL,
    PRIMARY KEY (file_sha256, sheet, row_number)
);
CREATE TABLE IF NOT EXISTS source_orders (
    order_id TEXT NOT NULL, line_id TEXT NOT NULL,
    file_sha256 TEXT NOT NULL, sheet TEXT NOT NULL, row_number INTEGER NOT NULL,
    description_column TEXT NOT NULL, baseline_version TEXT NOT NULL REFERENCES taxonomies(version),
    l1_id TEXT NOT NULL, row_fingerprint TEXT NOT NULL, warnings TEXT NOT NULL,
    PRIMARY KEY (order_id, line_id),
    FOREIGN KEY (order_id, line_id) REFERENCES order_lines(order_id, line_id),
    FOREIGN KEY (file_sha256, sheet, row_number)
        REFERENCES source_rows(file_sha256, sheet, row_number)
);
CREATE TABLE IF NOT EXISTS source_imports (
    id TEXT PRIMARY KEY, report TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalogues (
    id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
    definition TEXT NOT NULL, manifest TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS catalog_documents (
    id INTEGER PRIMARY KEY, catalogue_id TEXT NOT NULL REFERENCES catalogues(id),
    order_id TEXT NOT NULL, line_id TEXT NOT NULL, l1_id TEXT, l2_id TEXT, l3_id TEXT,
    payload TEXT NOT NULL, UNIQUE(catalogue_id,order_id,line_id)
);
CREATE INDEX IF NOT EXISTS catalog_scope ON catalog_documents(catalogue_id,l1_id,l2_id,l3_id);
CREATE TABLE IF NOT EXISTS catalog_entities (
    catalogue_id TEXT NOT NULL REFERENCES catalogues(id), id TEXT NOT NULL,
    payload TEXT NOT NULL, PRIMARY KEY(catalogue_id,id)
);
CREATE TABLE IF NOT EXISTS catalog_mentions (
    document_id INTEGER NOT NULL REFERENCES catalog_documents(id), entity_id TEXT NOT NULL,
    evidence TEXT NOT NULL, PRIMARY KEY(document_id,entity_id)
);
CREATE INDEX IF NOT EXISTS catalog_entity_lookup ON catalog_mentions(entity_id,document_id);
CREATE TABLE IF NOT EXISTS catalog_node_links (
    document_id INTEGER NOT NULL REFERENCES catalog_documents(id), node_id TEXT NOT NULL,
    level INTEGER NOT NULL, relation TEXT NOT NULL, parent_id TEXT,
    PRIMARY KEY(document_id,node_id)
);
CREATE INDEX IF NOT EXISTS catalog_node_lookup ON catalog_node_links(node_id,document_id);
CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
    original, taxonomy, entities, supplier, identifiers,
    tokenize='unicode61 remove_diacritics 2'
);
"""


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def serialize(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


class ConflictError(ValueError):
    """Conflitto di versione o dati: richiede una scelta esplicita del chiamante."""


class NotFoundError(ValueError):
    pass


@contextmanager
def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2, 3, 4):
            raise ValueError("Versione database non supportata")
        if version < 4:
            # Migration additive: conserva righe e testo L4 dei database v1.
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA + "PRAGMA user_version=4; COMMIT;")
        yield db
    finally:
        db.close()


class Repository:
    def __init__(self, path: Path):
        self.path = path

    def lines(self) -> list[OrderLine]:
        with connect(self.path) as db:
            rows = db.execute("SELECT * FROM order_lines ORDER BY order_id, line_id").fetchall()
        return [
            OrderLine(
                **{
                    **dict(row),
                    "amount": (Decimal(row["amount"]) if row["amount"] is not None else None),
                    "currency": row["currency"] or None,
                }
            )
            for row in rows
        ]

    def source_l1(self, version: str) -> dict[tuple[str, str], str]:
        with connect(self.path) as db:
            return {
                (row["order_id"], row["line_id"]): row["l1_id"]
                for row in db.execute(
                    "SELECT order_id,line_id,l1_id FROM source_orders WHERE baseline_version=?",
                    (version,),
                )
            }

    def provenance(self, order_id: str, line_id: str) -> dict:
        with connect(self.path) as db:
            row = db.execute(
                """SELECT m.*, r.cells, f.filename FROM source_orders m
                JOIN source_rows r USING (file_sha256,sheet,row_number)
                JOIN source_files f ON f.sha256=m.file_sha256
                WHERE m.order_id=? AND m.line_id=?""",
                (order_id, line_id),
            ).fetchone()
        if row is None:
            raise NotFoundError("Provenienza non disponibile per questa riga")
        result = dict(row)
        for field in ("cells", "warnings"):
            result[field] = json.loads(result[field])
        return result

    def save_taxonomy(self, version: str, nodes: list[TaxonomyNode]) -> bool:
        if not version.strip() or not nodes or any(node.level != 1 for node in nodes):
            raise ValueError("La baseline deve contenere una versione e soltanto categorie L1")
        validate_taxonomy(nodes)
        payload = serialize([asdict(node) for node in sorted(nodes, key=lambda node: node.id)])
        with connect(self.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(
                "SELECT payload FROM taxonomies WHERE version=?", (version,)
            ).fetchone()
            if old:
                if old[0] != payload:
                    raise ConflictError("Versione L1 immutabile: usare una nuova versione")
                return False
            db.execute("INSERT INTO taxonomies VALUES (?,?,?)", (version, payload, timestamp()))
        return True

    def taxonomy(self, version: str) -> list[TaxonomyNode]:
        with connect(self.path) as db:
            row = db.execute(
                "SELECT payload FROM taxonomies WHERE version=?", (version,)
            ).fetchone()
        if row is None:
            raise NotFoundError("Versione tassonomia inesistente")
        return [TaxonomyNode(**node) for node in json.loads(row[0])]

    def versions(self) -> list[dict]:
        with connect(self.path) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT version, created_at FROM taxonomies ORDER BY created_at"
                )
            ]

    def save_run(
        self,
        run_id: str,
        version: str,
        manifest: dict,
        nodes: list[TaxonomyNode],
        assignments: list[dict],
    ) -> None:
        validate_taxonomy(nodes)
        baseline = self.taxonomy(version)
        if sorted((asdict(n) for n in nodes if n.level == 1), key=lambda n: n["id"]) != [
            asdict(n) for n in baseline
        ]:
            raise ValueError("Il run non può modificare la baseline L1")
        for item in assignments:
            Assignment(**item["assignment"]).validate(nodes)
            if item["assignment"]["taxonomy_version"] != version:
                raise ValueError("Versione assegnazione differente dalla baseline")
        with connect(self.path) as db, db:
            db.execute(
                "INSERT INTO runs VALUES (?,?,?,?,?)",
                (
                    run_id,
                    version,
                    serialize(manifest),
                    serialize([asdict(n) for n in nodes]),
                    timestamp(),
                ),
            )
            db.executemany(
                "INSERT INTO assignments VALUES (?,?,?,?,0)",
                [
                    (
                        run_id,
                        item["assignment"]["order_id"],
                        item["assignment"]["line_id"],
                        serialize(item),
                    )
                    for item in assignments
                ],
            )

    def run(self, run_id: str) -> dict:
        with connect(self.path) as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError("Run inesistente")
            items = db.execute(
                "SELECT payload, revision FROM assignments WHERE run_id=? "
                "ORDER BY order_id,line_id",
                (run_id,),
            ).fetchall()
        return {
            **dict(row),
            "manifest": json.loads(row["manifest"]),
            "nodes": json.loads(row["nodes"]),
            "assignments": [{**json.loads(item[0]), "revision": item[1]} for item in items],
        }

    def runs(self) -> list[dict]:
        with connect(self.path) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,baseline_version,created_at FROM runs ORDER BY created_at DESC"
                )
            ]

    def add_node(self, run_id: str, node: TaxonomyNode, reviewer: str, reason: str) -> None:
        if node.level not in (2, 3):
            raise ValueError("Revisione manuale consentita solo su L2/L3")
        if not reviewer.strip() or not reason.strip():
            raise ValueError("Revisore e motivazione sono obbligatori")
        with connect(self.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT nodes FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError("Run inesistente")
            nodes = [TaxonomyNode(**n) for n in json.loads(row[0])] + [node]
            validate_taxonomy(nodes)
            db.execute(
                "UPDATE runs SET nodes=? WHERE id=?",
                (serialize([asdict(n) for n in nodes]), run_id),
            )
            db.execute(
                "INSERT INTO node_events (run_id,payload,reviewer,reason,created_at) "
                "VALUES (?,?,?,?,?)",
                (run_id, serialize(asdict(node)), reviewer, reason, timestamp()),
            )

    def review(
        self,
        run_id: str,
        assignment: Assignment,
        reviewer: str,
        reason: str,
        expected_revision: int,
    ) -> int:
        if not reviewer.strip() or not reason.strip():
            raise ValueError("Revisore e motivazione sono obbligatori")
        with connect(self.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if run is None:
                raise NotFoundError("Run inesistente")
            if assignment.taxonomy_version != run["baseline_version"]:
                raise ValueError("La revisione deve mantenere la versione L1 del run")
            assignment.validate([TaxonomyNode(**n) for n in json.loads(run["nodes"])])
            key = (run_id, assignment.order_id, assignment.line_id)
            row = db.execute(
                "SELECT payload, revision FROM assignments "
                "WHERE run_id=? AND order_id=? AND line_id=?",
                key,
            ).fetchone()
            if row is None:
                raise NotFoundError("Assegnazione inesistente")
            if row["revision"] != expected_revision:
                raise ConflictError("Assegnazione modificata da un'altra revisione: ricaricare")
            source = db.execute(
                "SELECT source_ref FROM order_lines WHERE order_id=? AND line_id=?", key[1:]
            ).fetchone()[0]
            if assignment.status == "approved" and source not in assignment.evidence:
                raise ValueError("L'approvazione deve citare la fonte della riga")
            payload = {
                **json.loads(row["payload"]),
                "assignment": asdict(assignment),
                "review": {"reviewer": reviewer, "reason": reason, "at": timestamp()},
            }
            after = serialize(payload)
            db.execute(
                "UPDATE assignments SET payload=?,revision=revision+1 "
                "WHERE run_id=? AND order_id=? AND line_id=?",
                (after, *key),
            )
            db.execute(
                "INSERT INTO review_events (run_id,order_id,line_id,reviewer,reason,"
                "before_payload,after_payload,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (*key, reviewer, reason, row["payload"], after, timestamp()),
            )
        return expected_revision + 1

    def audit(self, run_id: str) -> list[dict]:
        self.run(run_id)
        with connect(self.path) as db:
            assignments = [
                {"kind": "assignment_review", **dict(row)}
                for row in db.execute(
                    "SELECT * FROM review_events WHERE run_id=? ORDER BY id", (run_id,)
                )
            ]
            nodes = [
                {"kind": "node_added", **dict(row)}
                for row in db.execute(
                    "SELECT * FROM node_events WHERE run_id=? ORDER BY id", (run_id,)
                )
            ]
            return sorted(assignments + nodes, key=lambda event: (event["created_at"], event["id"]))
