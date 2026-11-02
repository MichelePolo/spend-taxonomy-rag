import io
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from spend_rag.domain import Assignment, OrderLine, TaxonomyNode, validate_taxonomy
from spend_rag.embeddings import LlamaEmbeddings
from spend_rag.ingestion import load_csv
from spend_rag.storage import import_lines

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/orders.synthetic.csv"


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)

    def csv(self, body):
        path = self.folder / "orders.csv"
        path.write_text(body, encoding="utf-8")
        return path

    def test_synthetic_orders_include_multiple_lines_and_credit(self):
        lines = load_csv(FIXTURE)
        self.assertEqual(len(lines), 12)
        self.assertEqual(len({line.order_id for line in lines}), 11)
        self.assertEqual(lines[-1].amount, Decimal("-100.00"))

    def test_preserves_l4_exactly(self):
        path = self.csv(
            'order_id,line_id,description,source_ref\n1,1,"  Licenza,\n  annuale  ",x\n'
        )
        line = load_csv(path)[0]
        self.assertEqual(line.description, "  Licenza,\n  annuale  ")
        self.assertEqual(line.embedding_text, "Licenza, annuale")

    def test_bad_csv_rejected(self):
        bodies = [
            "order_id,line_id\n1,1\n",
            "order_id,line_id,description,source_ref\n",
            "order_id,line_id,description,source_ref\n1,1, ,x\n",
            "order_id,line_id,description,source_ref\n1,1,a,x\n1,1,b,y\n",
            "order_id,line_id,description,source_ref\n1,1,a,x,extra\n",
            "order_id,line_id,description,source_ref\n1,1,a\n",
            "order_id,line_id,description,source_ref,amount\n1,1,a,x,NaN\n",
            "order_id,line_id,description,source_ref,amount\n1,1,a,x,abc\n",
            "order_id,line_id,description,source_ref,currency\n1,1,a,x,euro\n",
        ]
        for body in bodies:
            with self.subTest(body=body), self.assertRaises(ValueError):
                load_csv(self.csv(body))

    def test_duplicate_description_remains_two_purchase_lines(self):
        path = self.csv("order_id,line_id,description,source_ref\n1,1,Server,x\n2,1,Server,y\n")
        self.assertEqual(len(load_csv(path)), 2)

    def test_import_is_idempotent(self):
        db = self.folder / "test.sqlite3"
        lines = load_csv(FIXTURE)
        self.assertEqual(import_lines(db, lines), 12)
        self.assertEqual(import_lines(db, lines), 0)

    def test_conflicting_import_rolls_back_entire_batch(self):
        db = self.folder / "test.sqlite3"
        line = OrderLine("1", "1", "originale", "demo://1")
        import_lines(db, [line])
        with self.assertRaises(ValueError):
            import_lines(db, [replace(line, order_id="2"), replace(line, description="modificata")])
        with closing(sqlite3.connect(db)) as connection:
            rows = connection.execute("SELECT order_id, description FROM order_lines").fetchall()
        self.assertEqual(rows, [("1", "originale")])


class TaxonomyTests(unittest.TestCase):
    def setUp(self):
        self.nodes = [
            TaxonomyNode("sw", 1, "Software"),
            TaxonomyNode("lic", 2, "Licenze", "sw"),
            TaxonomyNode("ide", 3, "IDE", "lic"),
            TaxonomyNode("hw", 1, "Hardware"),
        ]

    def test_valid_path(self):
        Assignment("1", "1", "v1", "sw", "lic", "ide", "approved", ("demo://1",)).validate(
            self.nodes
        )

    def test_empty_assignment_is_reviewable(self):
        Assignment("1", "1", "v1").validate(self.nodes)

    def test_cannot_mix_branches_or_skip_levels(self):
        for ids in [("hw", "lic", "ide"), (None, "lic", None), ("sw", None, "ide")]:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                Assignment("1", "1", "v1", *ids).validate(self.nodes)

    def test_approval_requires_complete_path_and_evidence(self):
        for ids in [("sw", "lic", None), ("sw", "lic", "ide")]:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                Assignment("1", "1", "v1", *ids, status="approved").validate(self.nodes)

    def test_invalid_taxonomy(self):
        for nodes in [
            self.nodes + [self.nodes[0]],
            [TaxonomyNode("a", 3, "bad", "missing")],
            [TaxonomyNode("a", 1, "bad", "a")],
            [TaxonomyNode("a", 4, "L4 must be an order line")],
        ]:
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                validate_taxonomy(nodes)


class EmbeddingContractTests(unittest.TestCase):
    def response(self, vector):
        return io.BytesIO(json.dumps({"data": [{"index": 0, "embedding": vector}]}).encode())

    def opener(self, vector):
        return Mock(
            side_effect=lambda request, **kwargs: (
                io.BytesIO(b'{"tokens":[1,2,3]}')
                if request.full_url.endswith("/tokenize")
                else self.response(vector)
            )
        )

    def test_no_network_on_construction_or_empty_batch(self):
        opener = Mock(side_effect=AssertionError("network forbidden"))
        client = LlamaEmbeddings(opener=opener)
        self.assertEqual(client.encode([], task="query"), [])
        opener.assert_not_called()

    def test_prompt_task_and_mrl_normalization(self):
        opener = self.opener([1.0] * 768)
        vector = LlamaEmbeddings(dimensions=128, opener=opener).encode(
            ["server rack"], task="clustering"
        )[0]
        self.assertEqual(len(vector), 128)
        self.assertAlmostEqual(sum(value * value for value in vector), 1)
        request = opener.call_args.args[0]
        self.assertEqual(
            json.loads(request.data)["input"], ["task: clustering | query: server rack"]
        )

    def test_document_and_query_have_different_prefixes(self):
        opener = self.opener([1.0] * 768)
        client = LlamaEmbeddings(opener=opener)
        client.encode(["licenza"], task="document")
        client.encode(["licenza"], task="query")
        payloads = [
            json.loads(call.args[0].data)["input"][0]
            for call in opener.call_args_list
            if call.args[0].full_url.endswith("/v1/embeddings")
        ]
        self.assertEqual(
            payloads, ["title: none | text: licenza", "task: search result | query: licenza"]
        )

    def test_rejects_bad_vectors(self):
        for vector in [[1.0] * 767, [0.0] * 768, [math.nan] * 768, ["1"] * 768]:
            with self.subTest(kind=repr(vector[:1])), self.assertRaises(ValueError):
                LlamaEmbeddings(opener=self.opener(vector)).encode(["test"], task="query")

    def test_unavailable_server_is_not_replaced_with_fake_vectors(self):
        client = LlamaEmbeddings(opener=Mock(side_effect=ConnectionError("offline")))
        with self.assertRaises(ConnectionError):
            client.encode(["test"], task="query")

    def test_long_input_is_rejected_before_inference(self):
        opener = Mock(return_value=io.BytesIO(b'{"tokens":[1,2,3,4]}'))
        with self.assertRaisesRegex(ValueError, "nessun troncamento"):
            LlamaEmbeddings(opener=opener, max_tokens=3).encode(["test"], task="document")
        self.assertEqual(opener.call_count, 1)
        payload = json.loads(opener.call_args.args[0].data)
        self.assertEqual(payload["content"], "title: none | text: test")
        self.assertTrue(payload["add_special"])


class CliTests(unittest.TestCase):
    def test_doctor_does_not_import_ml(self):
        result = subprocess.run(
            [sys.executable, "-m", "spend_rag.cli", "doctor"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertFalse(json.loads(result.stdout)["inference_started"])

    def test_invalid_file_has_nonzero_exit(self):
        result = subprocess.run(
            [sys.executable, "-m", "spend_rag.cli", "validate-csv", "missing.csv"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
