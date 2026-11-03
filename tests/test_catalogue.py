import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from helpers import TestEncoder

from spend_rag.catalogue import Catalogue, build, normalized, propose, validate_entities
from spend_rag.domain import Assignment, OrderLine, TaxonomyNode
from spend_rag.repository import Repository, connect
from spend_rag.storage import import_lines
from spend_rag.vectors import EmbeddingSpec, VectorCache


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = Repository(self.root / "orders.sqlite3")
        self.repo.save_taxonomy("baseline", [TaxonomyNode("SW", 1, "Sviluppo software")])
        lines = [
            OrderLine(f"PO-{i:03}", "1", f"  Sviluppi di Nebula per progetto {i}  ", f"source:{i}")
            for i in range(135)
        ]
        lines += [
            OrderLine("BOTH", "1", "Sviluppi e migrazione Nebula 4D", "source:both"),
            OrderLine("UNKNOWN", "1", "NEBULA_4D - estensione contratto", "source:unknown"),
            OrderLine("OTHER", "1", "Assistenza Polar", "source:other"),
            OrderLine("XSS", "1", "<script>alert(1)</script> & dato originale", "source:xss"),
        ]
        import_lines(self.repo.path, lines)
        self.definition = {
            "baseline_version": "baseline",
            "origin": "synthetic_corpus",
            "families": [
                {
                    "id": "DEV",
                    "parent_id": "SW",
                    "label": "Realizzazione applicativa",
                    "description": "Creazione applicazioni",
                    "terms": ["sviluppi"],
                    "aliases": ["sviluppo", "development"],
                    "children": [
                        {
                            "id": "APP",
                            "label": "Applicazioni gestionali",
                            "description": "Applicazioni per la gestione",
                            "terms": ["progetto"],
                            "aliases": ["gestionali"],
                        }
                    ],
                },
                {
                    "id": "MIG",
                    "parent_id": "SW",
                    "label": "Trasferimento applicativo",
                    "description": "Spostamento tra ambienti",
                    "terms": ["migrazione"],
                    "aliases": ["migration"],
                    "children": [],
                },
            ],
            "entities": [
                {"id": "NEB", "label": "Nebula", "kind": "family", "aliases": []},
                {
                    "id": "NEB4",
                    "label": "Nebula 4D",
                    "kind": "product",
                    "parent_id": "NEB",
                    "aliases": ["Nebula4D"],
                },
            ],
        }
        with patch.object(
            self.repo,
            "source_l1",
            return_value={(line.order_id, line.line_id): "SW" for line in lines},
        ):
            self.run_id = propose(self.repo, self.definition)
        self.manifest = build(self.repo, self.run_id, self.definition)
        self.id = self.manifest["id"]
        self.catalogue = Catalogue(self.repo)

    def test_exact_product_enumeration_exceeds_semantic_top_k(self):
        first = self.catalogue.search(self.id, "NEBULA", limit=100)
        second = self.catalogue.search(self.id, "NEBULA", offset=100, limit=100)
        self.assertEqual(first["total"], 137)
        self.assertEqual(len(first["items"]) + len(second["items"]), 137)
        self.assertFalse(
            {r["order_id"] for r in first["items"]} & {r["order_id"] for r in second["items"]}
        )
        self.assertIn("UNKNOWN", {r["order_id"] for r in second["items"]})

    def test_normalization_keeps_digits_and_originals(self):
        self.assertEqual(normalized("NÉBULA_4D / Doc1"), "nebula 4d doc1")
        self.assertEqual(self.catalogue.search(self.id, "Nebula4D")["total"], 2)
        self.assertTrue(
            any(
                r["description"].startswith("  ")
                for r in self.catalogue.search(self.id, "Nebula")["items"]
            )
        )

    def test_product_version_does_not_merge_other_family_orders(self):
        self.assertEqual(self.catalogue.search(self.id, entity_id="NEB")["total"], 137)
        self.assertEqual(self.catalogue.search(self.id, entity_id="NEB4")["total"], 2)
        self.assertEqual(self.catalogue.search(self.id, "Nebula 4D")["total"], 2)

    def test_searches_labels_definitions_and_aliases(self):
        self.assertEqual(self.catalogue.search(self.id, "Realizzazione applicativa")["total"], 136)
        self.assertEqual(self.catalogue.search(self.id, "Creazione applicazioni")["total"], 136)
        self.assertEqual(self.catalogue.search(self.id, "development Nebula")["total"], 136)
        self.assertEqual(self.catalogue.search(self.id, "gestionali")["total"], 135)

    def test_multiple_activities_remain_proposals_reachable_in_both_branches(self):
        first = self.catalogue.search(self.id, l2_id="DEV", limit=200)
        second = self.catalogue.search(self.id, l2_id="MIG")
        self.assertIn("BOTH", {r["order_id"] for r in first["items"]})
        self.assertEqual([r["order_id"] for r in second["items"]], ["BOTH"])
        self.assertIsNone(second["items"][0]["assignment"]["l2_id"])
        self.assertEqual(second["items"][0]["assignment"]["status"], "proposed")

    def test_facets_and_unassigned_are_query_scoped(self):
        result = self.catalogue.search(self.id, "Nebula")
        self.assertEqual(
            {r["id"]: r["count"] for r in result["facets"]["l2"]}, {None: 1, "DEV": 136, "MIG": 1}
        )
        self.assertEqual(
            self.catalogue.search(self.id, "Nebula", l2_id="__unassigned__")["total"], 1
        )
        self.assertEqual(
            self.catalogue.search(self.id, "Nebula", l2_id="DEV", l3_id="APP")["total"], 135
        )

    def test_typo_is_suggestion_not_silent_assertion(self):
        result = self.catalogue.search(self.id, "Nebulla")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["suggestions"][0]["query"], "nebula")

    def test_child_facets_and_unassigned_are_scoped_to_selected_parent(self):
        # La riga BOTH appartiene a due attività; un figlio della migrazione
        # non deve comparire nel selettore dello sviluppo.
        self.definition["families"][1]["children"] = [
            {
                "id": "MIG-APP",
                "label": "Migrazione applicativa",
                "description": "Trasferimento applicazioni",
                "terms": ["migrazione"],
            }
        ]
        lines = self.repo.lines()
        with patch.object(
            self.repo,
            "source_l1",
            return_value={(line.order_id, line.line_id): "SW" for line in lines},
        ):
            run_id = propose(self.repo, self.definition)
        catalogue_id = build(self.repo, run_id, self.definition)["id"]
        result = self.catalogue.search(catalogue_id, l2_id="DEV")
        self.assertEqual(
            {r["id"]: r["count"] for r in result["facets"]["l3"]}, {None: 1, "APP": 135}
        )
        missing = self.catalogue.search(catalogue_id, l2_id="DEV", l3_id="__unassigned__")
        self.assertEqual([r["order_id"] for r in missing["items"]], ["BOTH"])
        with self.assertRaisesRegex(ValueError, "rami diversi"):
            self.catalogue.search(catalogue_id, l2_id="DEV", l3_id="MIG-APP")

    def test_build_rejects_mismatched_baseline(self):
        with self.assertRaisesRegex(ValueError, "Baseline"):
            build(self.repo, self.run_id, {**self.definition, "baseline_version": "different"})

    def test_reviewed_snapshot_drops_obsolete_alternatives_and_keeps_old_version(self):
        self.repo.review(
            self.run_id,
            Assignment("BOTH", "1", "baseline", "SW", "DEV", "APP", "approved", ("source:both",)),
            "reviewer",
            "Originale verificato",
            0,
        )
        updated = build(self.repo, self.run_id, self.definition)["id"]
        self.assertNotEqual(updated, self.id)
        self.assertEqual(self.catalogue.search(self.id, l2_id="MIG")["total"], 1)
        self.assertEqual(self.catalogue.search(updated, l2_id="MIG")["total"], 0)
        rows = self.catalogue.search(updated, "Nebula 4D")["items"]
        reviewed = next(row for row in rows if row["order_id"] == "BOTH")
        self.assertEqual(reviewed["assignment"]["status"], "approved")
        self.assertEqual(reviewed["candidate_paths"], [])

    def test_technical_reference_is_evidence_not_universal_product_alias(self):
        import_lines(
            self.repo.path,
            [OrderLine("METHOD", "1", "Chiamata a GetNebulaProfile", "source:method")],
        )
        self.definition["entities"][0]["references"] = ["GetNebulaProfile"]
        lines = self.repo.lines()
        with patch.object(
            self.repo,
            "source_l1",
            return_value={(line.order_id, line.line_id): "SW" for line in lines},
        ):
            run_id = propose(self.repo, self.definition)
        catalogue_id = build(self.repo, run_id, self.definition)["id"]
        self.assertEqual(self.catalogue.search(catalogue_id, "Nebula")["total"], 138)
        result = self.catalogue.search(catalogue_id, "GetNebulaProfile")
        self.assertEqual(result["total"], 1)
        self.assertEqual(
            result["items"][0]["entities"][0]["evidence"]["relation"], "technical_reference"
        )

    def test_fts_syntax_is_literal_and_does_not_escape_filters(self):
        self.assertEqual(self.catalogue.search(self.id, '" OR *', entity_id="NEB4")["total"], 0)
        self.assertEqual(self.catalogue.search(self.id, '"; DROP TABLE order_lines;--')["total"], 0)
        self.assertEqual(len(self.repo.lines()), 139)

    def test_invalid_filters_fail(self):
        for kwargs in (
            {"l1_id": "DEV"},
            {"l2_id": "missing"},
            {"entity_id": "missing"},
            {"offset": -1},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.catalogue.search(self.id, **kwargs)

    def test_snapshot_build_is_idempotent_and_originals_are_preserved(self):
        self.assertEqual(build(self.repo, self.run_id, self.definition), self.manifest)
        with connect(self.repo.path) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM catalog_documents").fetchone()[0], 139
            )
        self.repo.add_node(self.run_id, TaxonomyNode("NEW", 2, "Nuova", "SW"), "reviewer", "test")
        self.assertNotIn("NEW", {n["id"] for n in self.catalogue.info(self.id)["nodes"]})

    def test_alias_collisions_and_entity_cycles_are_rejected(self):
        for entities in (
            [
                {"id": "A", "label": "Alpha", "aliases": ["same"], "kind": "product"},
                {"id": "B", "label": "Beta", "aliases": ["same"], "kind": "product"},
            ],
            [{"id": "A", "label": "Alpha", "parent_id": "A", "kind": "family"}],
        ):
            with self.assertRaises(ValueError):
                validate_entities(entities)

    def test_semantic_candidates_respect_scope_before_top_k(self):
        cache = VectorCache(self.repo, EmbeddingSpec("test", "v1", 3), TestEncoder())
        cache.index()
        result = self.catalogue.possible(self.id, "unrelated", cache, limit=2, entity_id="NEB4")
        self.assertEqual({r["order_id"] for r in result["items"]}, {"BOTH", "UNKNOWN"})
        self.assertFalse(result["exhaustive"])
        self.assertTrue(all("category_links" in row for row in result["items"]))
        self.assertEqual(
            self.catalogue.possible(self.id, "Nebula", cache, entity_id="NEB4")["items"], []
        )

    @unittest.skipUnless(
        all(importlib.util.find_spec(x) for x in ("fastapi", "httpx")), "extra api"
    )
    def test_http_catalogue_end_to_end(self):
        from fastapi.testclient import TestClient

        from spend_rag.api import create_app
        from spend_rag.settings import Settings

        with TestClient(create_app(Settings(data_dir=self.root))) as client:
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn("script-src 'self'", home.headers["content-security-policy"])
            self.assertEqual(client.get("/static/app.js").status_code, 200)
            self.assertEqual(client.get("/catalogues").json()[0]["id"], self.id)
            result = client.get(
                f"/catalogues/{self.id}/search", params={"q": "Nebula", "limit": 100}
            ).json()
            self.assertEqual(result["total"], 137)
            self.assertEqual(
                client.get(f"/catalogues/{self.id}/search", params={"l2_id": "nope"}).status_code,
                422,
            )
