import hashlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from helpers import TestEncoder

from spend_rag.discovery import DiscoveryConfig, discover
from spend_rag.repository import ConflictError, Repository, connect
from spend_rag.settings import Settings
from spend_rag.source_bundle import HEADERS, baseline_from_text, import_bundle, source_reports
from spend_rag.vectors import EmbeddingSpec, VectorCache
from spend_rag.xlsx import NS, Workbook


def write_xlsx(path, role, rows, *, shared=False):
    root = ET.Element(NS + "worksheet")
    data = ET.SubElement(root, NS + "sheetData")
    strings = ET.Element(NS + "sst")
    headers = {chr(65 + i): value for i, value in enumerate(HEADERS[role])}
    for number, values in enumerate([headers, *rows], 1):
        row = ET.SubElement(data, NS + "row", r=str(number))
        for column, value in values.items():
            if isinstance(value, dict):
                cell = ET.SubElement(row, NS + "c", r=f"{column}{number}")
                ET.SubElement(cell, NS + "f").text = value["formula"]
                ET.SubElement(cell, NS + "v").text = value["cached"]
            elif shared:
                cell = ET.SubElement(row, NS + "c", r=f"{column}{number}", t="s")
                ET.SubElement(cell, NS + "v").text = str(len(strings))
                item = ET.SubElement(strings, NS + "si")
                ET.SubElement(item, NS + "t").text = value
            else:
                cell = ET.SubElement(row, NS + "c", r=f"{column}{number}", t="inlineStr")
                inline = ET.SubElement(cell, NS + "is")
                ET.SubElement(inline, NS + "t").text = value
    with ZipFile(path, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(root))
        archive.writestr(
            "xl/workbook.xml",
            """
            <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <sheets><sheet name="Acquisti" sheetId="1" r:id="rId1"/></sheets></workbook>""",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            """
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
            <Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>""",
        )
        if shared:
            archive.writestr("xl/sharedStrings.xml", ET.tostring(strings))


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.folder = self.root / "sources"
        self.folder.mkdir()
        self.database = self.root / "orders.sqlite3"
        self.repo = Repository(self.database)
        (self.folder / "baseline.txt").write_text(
            "Email sintetica\n1. Software\nL2: Proposta vecchia\nL3: Da non adottare\n"
            "2. Hardware\n",
            encoding="utf-8",
        )
        first = {
            "A": "Software",
            "B": "Vecchia L2",
            "C": "Vecchia L3",
            "D": "Licenza",
            "E": "Esempio S.P.A.",
            "F": "001",
            "G": "COMPOSITO CON PROFILO FORNITORE",
            "H": "Licenza breve",
            "I": "  Licenza\n originale  ",
            "L": "SW",
            "N": "100",
            "O": "80",
            "P": "",
        }
        self.rows = [
            first,
            dict(first),
            {
                **first,
                "E": "Esempio SPA",
                "I": "",
                "H": "  Descrizione breve  ",
                "D": {"formula": '"etichetta"', "cached": "0"},
            },
        ]
        write_xlsx(self.folder / "orders.xlsx", "orders", self.rows)
        write_xlsx(
            self.folder / "list.xlsx",
            "supplier_catalogue",
            [
                {"A": "Esempio S.P.A.", "B": "Licenza", "C": "COMPOSITO"},
            ],
            shared=True,
        )
        write_xlsx(
            self.folder / "summary.xlsx",
            "supplier_summary",
            [
                {"A": "Esempio SPA", "B": "• Licenze\n• Servizi"},
            ],
            shared=True,
        )

    def test_all_rows_originals_and_references_preserved_idempotently(self):
        result = import_bundle(self.folder, self.database)
        self.assertEqual(result["inserted"], 3)
        self.assertEqual(result["duplicate_excess_rows_preserved"], 1)
        self.assertEqual(result["cross_supplier_order_ids"], 1)
        self.assertEqual(
            result["rows"],
            {
                "orders": 3,
                "supplier_catalogue": 1,
                "supplier_summary": 1,
            },
        )
        self.assertEqual(result["warnings"]["source_formula_preserved_not_evaluated"], 1)
        lines = self.repo.lines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(len({line.line_id for line in lines}), 3)
        self.assertEqual({line.order_id for line in lines}, {"001"})
        self.assertEqual(
            {line.description for line in lines},
            {
                "  Licenza\n originale  ",
                "  Descrizione breve  ",
            },
        )
        self.assertTrue(all(line.amount is None and line.currency is None for line in lines))
        self.assertEqual(import_bundle(self.folder, self.database)["inserted"], 0)
        self.assertEqual(source_reports(self.database)[0], result)
        with connect(self.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM source_rows").fetchone()[0], 8)
            for file in db.execute("SELECT * FROM source_files"):
                self.assertEqual(hashlib.sha256(file["content"]).hexdigest(), file["sha256"])
                self.assertEqual(file["content"], (self.folder / file["filename"]).read_bytes())
        for line in lines:
            origin = self.repo.provenance(line.order_id, line.line_id)
            self.assertEqual(
                origin["cells"][origin["description_column"]]["value"], line.description
            )
            if origin["description_column"] == "H":
                self.assertEqual(origin["cells"]["D"]["formula"], '"etichetta"')
                self.assertEqual(origin["cells"]["D"]["value"], "0")

    def test_changed_bundle_does_not_double_count_corpus(self):
        import_bundle(self.folder, self.database)
        self.rows[0] = {**self.rows[0], "I": "Nuova revisione"}
        write_xlsx(self.folder / "orders.xlsx", "orders", self.rows)
        with self.assertRaises(ConflictError):
            import_bundle(self.folder, self.database)
        self.assertEqual(len(self.repo.lines()), 3)

    def test_bad_late_row_rolls_back_sources_taxonomy_and_orders(self):
        self.rows.append({**self.rows[0], "A": "Sconosciuta"})
        write_xlsx(self.folder / "orders.xlsx", "orders", self.rows)
        with self.assertRaisesRegex(ValueError, "L1 non riconosciuto"):
            import_bundle(self.folder, self.database)
        with connect(self.database) as db:
            for table in (
                "order_lines",
                "source_rows",
                "source_files",
                "taxonomies",
                "source_imports",
            ):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)

    def test_formula_in_original_description_is_not_imported_as_cached_zero(self):
        self.rows[0] = {**self.rows[0], "I": {"formula": '"test"', "cached": "0"}}
        write_xlsx(self.folder / "orders.xlsx", "orders", self.rows)
        with self.assertRaisesRegex(ValueError, "Formula in campo"):
            import_bundle(self.folder, self.database)
        self.assertEqual(self.repo.lines(), [])

    def test_source_l1_is_preserved_without_using_legacy_l2_l3(self):
        result = import_bundle(self.folder, self.database)
        encoder = TestEncoder()
        cache = VectorCache(self.repo, EmbeddingSpec("test", "v1", 3), encoder)
        run = discover(self.repo, cache, result["baseline_version"], DiscoveryConfig())
        self.assertEqual(encoder.calls, [])  # Small group; no classification or clustering.
        self.assertEqual(run["manifest"]["source_l1_preserved"], 3)
        for proposal in run["assignments"]:
            self.assertIsNotNone(proposal["assignment"]["l1_id"])
            self.assertIsNone(proposal["assignment"]["l2_id"])
            self.assertIsNone(proposal["l1_score"])
            self.assertEqual(proposal["assignment"]["status"], "proposed")

    @unittest.skipUnless(
        all(importlib.util.find_spec(name) is not None for name in ("fastapi", "httpx")),
        "Installa extra api e gruppo dev per il test API",
    )
    def test_api_exposes_provenance_and_unknown_currency(self):
        from fastapi.testclient import TestClient

        from spend_rag.api import create_app

        import_bundle(self.folder, self.database)
        with TestClient(create_app(Settings(data_dir=self.root))) as client:
            lines = client.get("/orders").json()["items"]
            self.assertIsNone(lines[0]["currency"])
            response = client.get(
                "/sources/provenance",
                params={
                    "order_id": lines[0]["order_id"],
                    "line_id": lines[0]["line_id"],
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn("I", response.json()["cells"])
            self.assertEqual(len(client.get("/sources/reports").json()), 1)

    def test_shared_strings_and_inline_strings_produce_same_text(self):
        content = self.folder / "test.xlsx"
        rows = [{"A": "  Unicode à\n• Test  ", "B": ""}]
        results = []
        for shared in (True, False):
            write_xlsx(content, "supplier_summary", rows, shared=shared)
            with Workbook(io.BytesIO(content.read_bytes())) as workbook:
                results.append(list(workbook.rows(workbook.sheets[0]))[1][1]["A"]["value"])
        self.assertEqual(results, [rows[0]["A"]] * 2)

    def test_ambiguous_baseline_numbering_rejected(self):
        for text in ("Nessuna categoria", "1. SW\n3. HW", "1. SW\n2. SW"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                baseline_from_text(text)
