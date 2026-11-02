import csv
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from helpers import TestEncoder, setup_repository, split_in_half

from spend_rag.discovery import DiscoveryConfig, density_clusters, discover
from spend_rag.domain import Assignment, OrderLine, TaxonomyNode
from spend_rag.ingestion import parse_csv
from spend_rag.repository import ConflictError, Repository, connect
from spend_rag.service import export_csv, export_records, review_catalogue
from spend_rag.storage import import_lines
from spend_rag.vectors import (
    DisabledEncoder,
    EmbeddingSpec,
    IndexNotReadyError,
    InferenceDisabledError,
    VectorCache,
    evidence_answer,
)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "orders.sqlite3"
        self.repo, self.cache, self.encoder = setup_repository(self.path)

    def discover(self):
        return discover(
            self.repo,
            self.cache,
            "company-v1",
            DiscoveryConfig(min_cluster_size=2),
            clusterer=split_in_half,
        )

    def test_l1_is_immutable_and_import_idempotent(self):
        nodes = self.repo.taxonomy("company-v1")
        self.assertFalse(self.repo.save_taxonomy("company-v1", list(reversed(nodes))))
        nodes[0] = replace(nodes[0], label="cambiato")
        with self.assertRaises(ConflictError):
            self.repo.save_taxonomy("company-v1", nodes)
        self.assertNotEqual(self.repo.taxonomy("company-v1")[0].label, "cambiato")

    def test_migration_preserves_v1_data(self):
        path = Path(self.tmp.name) / "v1.sqlite3"
        db = sqlite3.connect(path)
        db.executescript("""CREATE TABLE order_lines (
            order_id TEXT, line_id TEXT, description TEXT, source_ref TEXT,
            supplier TEXT, amount TEXT, currency TEXT, PRIMARY KEY(order_id,line_id));
            PRAGMA user_version=1;""")
        db.execute(
            "INSERT INTO order_lines VALUES (?,?,?,?,?,?,?)",
            ("001", "01", "  Testo originale  ", "doc:1", "", "12.34", "EUR"),
        )
        db.commit()
        db.close()
        migrated = Repository(path)
        self.assertEqual(migrated.lines()[0].description, "  Testo originale  ")
        self.assertEqual(str(migrated.lines()[0].amount), "12.34")
        migrated.save_taxonomy("v1", [TaxonomyNode("SW", 1, "Software")])

    def test_full_hierarchy_is_proposed_and_preserves_baseline(self):
        before = self.repo.taxonomy("company-v1")
        run = self.discover()
        self.assertEqual(run["manifest"]["summary"]["complete_paths"], 16)
        self.assertEqual(
            {item["assignment"]["status"] for item in run["assignments"]}, {"proposed"}
        )
        self.assertEqual(self.repo.taxonomy("company-v1"), before)
        self.assertFalse(run["manifest"]["thresholds_calibrated"])
        self.assertEqual(len([node for node in run["nodes"] if node["level"] == 2]), 2)
        self.assertEqual(len([node for node in run["nodes"] if node["level"] == 3]), 4)

    def test_l2_can_use_larger_groups_than_l3(self):
        sizes = []

        def record_size(vectors, config):
            sizes.append(config.min_cluster_size)
            return split_in_half(vectors, config)

        run = discover(
            self.repo,
            self.cache,
            "company-v1",
            DiscoveryConfig(min_cluster_size=2, l2_min_cluster_size=6),
            record_size,
        )
        self.assertEqual(sizes, [6, 2, 2])
        self.assertEqual(run["manifest"]["summary"]["complete_paths"], 16)
        catalogue = review_catalogue(self.repo, run["id"])
        self.assertEqual(sum(node["purchase_rows"] for node in catalogue if node["level"] == 3), 16)
        originals = {(line.description, line.source_ref) for line in self.repo.lines()}
        for node in catalogue:
            self.assertLessEqual(len(node["examples"]), 5)
            self.assertTrue(
                all(
                    (example["description"], example["source_ref"]) in originals
                    for example in node["examples"]
                )
            )

    def test_small_groups_and_outliers_remain_reviewable(self):
        small = discover(self.repo, self.cache, "company-v1", DiscoveryConfig(min_cluster_size=20))
        self.assertEqual(small["manifest"]["summary"]["complete_paths"], 0)
        self.assertEqual(small["assignments"][0]["reason"], "l2_insufficient_samples")
        noise = discover(
            self.repo,
            self.cache,
            "company-v1",
            DiscoveryConfig(min_cluster_size=2),
            clusterer=lambda vectors, config: [-1] * len(vectors),
        )
        self.assertTrue(all(item["assignment"]["l2_id"] is None for item in noise["assignments"]))
        self.assertEqual(noise["assignments"][0]["reason"], "l2_outlier")

    def test_ambiguous_l1_is_not_forced(self):
        import_lines(
            self.path, [OrderLine("AMB", "1", "Prestazioni come da accordi", "demo://amb")]
        )
        run = self.discover()
        ambiguous = next(
            item for item in run["assignments"] if item["assignment"]["order_id"] == "AMB"
        )
        self.assertEqual(ambiguous["assignment"]["status"], "unassigned")
        self.assertIsNone(ambiguous["assignment"]["l1_id"])
        self.assertEqual(ambiguous["l1_margin"], 0)
        self.assertEqual(len(run["manifest"]["l1_review_candidates"]), 1)

    def test_review_is_audited_and_stale_revision_rejected(self):
        run = self.discover()
        assignment = Assignment(**{**run["assignments"][0]["assignment"], "status": "approved"})
        self.assertEqual(self.repo.review(run["id"], assignment, "Michele", "Verificato", 0), 1)
        with self.assertRaises(ConflictError):
            self.repo.review(run["id"], assignment, "Altro", "Ritenta", 0)
        events = self.repo.audit(run["id"])
        self.assertEqual(len(events), 1)
        self.assertEqual(
            json.loads(events[0]["before_payload"])["assignment"]["status"], "proposed"
        )
        self.assertEqual(json.loads(events[0]["after_payload"])["assignment"]["status"], "approved")

    def test_approval_requires_actual_source_and_version(self):
        run = self.discover()
        assignment = Assignment(**{**run["assignments"][0]["assignment"], "status": "approved"})
        for invalid in [
            replace(assignment, evidence=("inventata",)),
            replace(assignment, taxonomy_version="altra"),
        ]:
            with self.assertRaises(ValueError):
                self.repo.review(run["id"], invalid, "Michele", "Test", 0)
        self.assertEqual(self.repo.audit(run["id"]), [])

    def test_manual_nodes_cannot_modify_l1_and_are_audited(self):
        run = self.discover()
        with self.assertRaises(ValueError):
            self.repo.add_node(run["id"], TaxonomyNode("NEW", 1, "Nuovo L1"), "M", "Test")
        self.repo.add_node(
            run["id"],
            TaxonomyNode("MANUAL", 2, "Famiglia manuale", "SW"),
            "M",
            "Caso raro validato",
        )
        self.assertEqual(self.repo.audit(run["id"])[0]["kind"], "node_added")

    def test_export_preserves_multiline_l4_and_all_order_identities(self):
        run = self.discover()
        records = export_records(self.repo, run["id"])
        rows = list(csv.DictReader(io.StringIO(export_csv(self.repo, run["id"]))))
        originals = self.repo.lines()
        self.assertEqual(len(records), len(originals))
        self.assertEqual(
            [row["l4_description"] for row in rows], [line.description for line in originals]
        )
        self.assertEqual([row["line_id"] for row in rows], [line.line_id for line in originals])
        import_lines(self.path, [OrderLine("LATER", "1", "Licenza aggiunta", "demo://later")])
        self.assertEqual(len(export_records(self.repo, run["id"])), len(originals))

    def test_failed_discovery_does_not_publish_partial_run(self):
        def broken(vectors, config):
            raise RuntimeError("test failure")

        with self.assertRaises(RuntimeError):
            discover(
                self.repo, self.cache, "company-v1", DiscoveryConfig(min_cluster_size=2), broken
            )
        self.assertEqual(self.repo.runs(), [])


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo, self.cache, self.encoder = setup_repository(Path(self.tmp.name) / "cache.db", 3)

    def test_index_resumes_after_server_failure(self):
        self.encoder.fail_after = 1
        with self.assertRaises(ConnectionError):
            self.cache.index()
        self.assertEqual(self.cache.coverage()["indexed"], 1)
        self.encoder.fail_after = None
        result = self.cache.index()
        self.assertEqual(result, {"lines": 3, "cached": 1, "computed": 2})
        self.assertEqual(len(self.encoder.calls), 3)
        self.assertEqual(self.cache.index()["computed"], 0)

    def test_cache_survives_restart_and_separates_spaces(self):
        self.cache.get("Licenza", "document")
        reopened = VectorCache(self.repo, self.cache.spec, DisabledEncoder())
        self.assertEqual(reopened.get("Licenza", "document"), [1, 0, 0])
        for changed in [
            replace(self.cache.spec, revision="new"),
            replace(self.cache.spec, model="new"),
            replace(self.cache.spec, dimensions=2),
        ]:
            with self.assertRaises(InferenceDisabledError):
                VectorCache(self.repo, changed, DisabledEncoder()).get("Licenza", "document")
        for task in ("query", "classification", "clustering"):
            with self.assertRaises(InferenceDisabledError):
                reopened.get("Licenza", task)
        with self.assertRaises(InferenceDisabledError):
            reopened.get("Licenza cambiata", "document")

    def test_clustering_index_has_progress_and_does_not_fill_document_index(self):
        progress = []
        self.cache.index("clustering", progress.append)
        self.assertEqual({task for _, task in self.encoder.calls}, {"clustering"})
        self.assertEqual(self.cache.coverage()["indexed"], 0)
        self.assertEqual(
            progress[-1],
            {
                "task": "clustering",
                "processed": 3,
                "total": 3,
                "cached": 0,
            },
        )
        self.assertEqual(self.cache.index("clustering")["computed"], 0)

    def test_streaming_search_keeps_best_candidates_and_stable_ties(self):
        import_lines(
            self.repo.path,
            [
                OrderLine(f"HARD-{i:03}", "1", f"Server rack {i}", f"demo://server/{i}")
                for i in range(15)
            ],
        )
        self.cache.index()
        hits = self.cache.search("server", top_k=3)
        self.assertEqual([hit["order_id"] for hit in hits], ["HARD-000", "HARD-001", "HARD-002"])

    def test_incomplete_index_is_not_silently_searched(self):
        with self.assertRaises(IndexNotReadyError):
            self.cache.search("licenza")
        self.assertEqual(self.encoder.calls, [])

    def test_search_ranks_and_returns_source_citations(self):
        import_lines(self.repo.path, [OrderLine("HARD", "1", "Server rack", "demo://server")])
        self.cache.index()
        hits = self.cache.search("server", top_k=1)
        self.assertEqual(hits[0]["order_id"], "HARD")
        self.assertAlmostEqual(hits[0]["score"], 1)
        answer = evidence_answer(self.cache, "server", min_score=0.9)
        self.assertEqual(answer["citations"][0]["source_ref"], "demo://server")
        self.assertEqual(answer["answer"], "[S1] Server rack")

    def test_abstains_if_no_evidence_passes_threshold(self):
        self.cache.index()
        answer = evidence_answer(self.cache, "server", min_score=0.9)
        self.assertTrue(answer["abstained"])
        self.assertEqual(answer["citations"], [])

    def test_corrupted_cache_is_rejected(self):
        self.cache.get("licenza", "document")
        with connect(self.repo.path) as db, db:
            db.execute("UPDATE vector_cache SET vector=?", (b"bad",))
        with self.assertRaises(ValueError):
            self.cache.get("licenza", "document")

    def test_bad_encoder_output_never_persisted(self):
        encoder = TestEncoder()
        for dimensions in (2, 4):
            cache = VectorCache(self.repo, EmbeddingSpec("test", "v1", dimensions), encoder)
            with self.assertRaises(ValueError):
                cache.get("licenza", "document")
        with connect(self.repo.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM vector_cache").fetchone()[0], 0)


class OfflineTests(unittest.TestCase):
    def test_small_clustering_does_not_import_analytics(self):
        self.assertEqual(density_clusters([[1, 0]], DiscoveryConfig()), [-1])
        self.assertNotIn("torch", sys.modules)
        self.assertNotIn("umap", sys.modules)

    def test_csv_invalid_quote_rejected(self):
        with self.assertRaises(ValueError):
            parse_csv('order_id,line_id,description,source_ref\n1,1,"unclosed,x\n')

    def test_cli_workflow_from_existing_fixture(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            db = str(Path(folder) / "cli.db")

            def run(*args):
                return subprocess.run(
                    [sys.executable, "-m", "spend_rag.cli", *args, "--db", db],
                    capture_output=True,
                    text=True,
                    check=True,
                )

            result = run("import-csv", str(root / "fixtures/orders.synthetic.csv"))
            self.assertEqual(json.loads(result.stdout)["inserted"], 12)
            run("import-taxonomy", str(root / "config/taxonomy.example.json"))
            self.assertEqual(len(json.loads(run("taxonomies").stdout)), 1)
            self.assertEqual(json.loads(run("index-status").stdout)["missing"], 12)
