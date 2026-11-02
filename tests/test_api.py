import importlib.util
import tempfile
import unittest
from pathlib import Path

API_INSTALLED = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "httpx"))


@unittest.skipUnless(API_INSTALLED, "Installa extra api e gruppo dev per il test API")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from helpers import setup_repository

        from spend_rag.api import create_app
        from spend_rag.settings import Settings

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder = Path(self.tmp.name)
        self.repo, self.cache, self.encoder = setup_repository(folder / "orders.sqlite3", 2)
        self.settings = Settings(data_dir=folder)
        self.client = TestClient(create_app(self.settings, self.cache))
        self.addCleanup(self.client.close)

    def test_health_does_not_claim_model_readiness(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["inference_loaded"])
        self.assertFalse(response.json()["inference_enabled"])
        self.assertEqual(self.client.get("/capabilities").json()["rag"], "extractive")
        self.assertEqual(self.encoder.calls, [])

    def test_import_preview_does_not_persist(self):
        body = {"csv": "order_id,line_id,description,source_ref\nNEW,1,Server,demo://new\n"}
        self.assertEqual(self.client.post("/imports/preview", json=body).json()["lines"], 1)
        self.assertEqual(self.client.get("/orders").json()["total"], 2)
        self.assertEqual(self.client.post("/imports/csv", json=body).json()["inserted"], 1)
        self.assertEqual(self.client.post("/imports/csv", json=body).json()["inserted"], 0)
        body["csv"] = body["csv"].replace("Server", "Server modificato")
        self.assertEqual(self.client.post("/imports/csv", json=body).status_code, 409)

    def test_search_and_answers_have_citations(self):
        self.assertEqual(self.client.post("/search", json={"query": "licenza"}).status_code, 422)
        self.assertEqual(self.client.post("/index").json()["computed"], 2)
        answer = self.client.post("/answers", json={"query": "licenza"}).json()
        self.assertFalse(answer["abstained"])
        self.assertEqual(answer["mode"], "extractive")
        self.assertEqual(answer["citations"][0]["source_ref"], "demo://orders/0#line=01")
        self.assertEqual(self.client.get("/index").json()["missing"], 0)

    def test_manual_review_export_and_audit_workflow(self):
        response = self.client.post("/runs", json={"version": "company-v1"})
        self.assertEqual(response.status_code, 200, response.text)
        run = response.json()
        for node in [
            {"id": "manual-l2", "level": 2, "label": "Licenze", "parent_id": "SW"},
            {"id": "manual-l3", "level": 3, "label": "IDE", "parent_id": "manual-l2"},
        ]:
            response = self.client.post(
                f"/runs/{run['id']}/nodes",
                json={
                    "node": node,
                    "reviewer": "Revisore",
                    "reason": "Classificazione di gruppo raro",
                },
            )
            self.assertEqual(response.status_code, 200, response.text)
        body = {
            **run["assignments"][0]["assignment"],
            "l2_id": "manual-l2",
            "l3_id": "manual-l3",
            "status": "approved",
            "reviewer": "Revisore",
            "reason": "Verifica ordine",
            "expected_revision": 0,
        }
        url = f"/runs/{run['id']}/reviews"
        response = self.client.post(url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["revision"], 1)
        self.assertEqual(self.client.post(url, json=body).status_code, 409)
        exported = self.client.get(f"/runs/{run['id']}/export").json()
        self.assertEqual(exported[0]["l4_description"], self.repo.lines()[0].description)
        self.assertEqual(exported[0]["status"], "approved")
        self.assertIn(
            "text/csv",
            self.client.get(f"/runs/{run['id']}/export?format=csv").headers["content-type"],
        )
        self.assertEqual(len(self.client.get(f"/runs/{run['id']}/audit").json()), 3)

    def test_errors_and_input_validation(self):
        self.assertEqual(self.client.get("/runs/missing").status_code, 404)
        self.assertEqual(
            self.client.post("/search", json={"query": "x", "top_k": 101}).status_code, 422
        )
        self.assertEqual(
            self.client.post("/imports/csv", json={"path": "/etc/passwd"}).status_code, 422
        )
        self.assertEqual(self.client.post("/imports/csv", json={"csv": "bad csv"}).status_code, 422)
        response = self.client.post(
            "/taxonomies",
            json={"version": "company-v1", "nodes": [{"id": "SW", "level": 1, "label": "Changed"}]},
        )
        self.assertEqual(response.status_code, 409)

    def test_inference_remains_disabled_by_default(self):
        from fastapi.testclient import TestClient

        from spend_rag.api import create_app

        with TestClient(create_app(self.settings)) as client:
            response = client.post("/index")
            self.assertEqual(response.status_code, 503)
            self.assertIn("ENABLE_INFERENCE", response.json()["detail"])
        self.assertEqual(self.encoder.calls, [])

    def test_existing_job_rejected_without_starting_another(self):
        import threading
        from unittest.mock import patch

        started = threading.Event()
        release = threading.Event()

        def busy():
            started.set()
            release.wait(timeout=5)
            return {"computed": 0}

        with patch.object(self.cache, "index", busy):
            thread = threading.Thread(target=lambda: self.client.post("/index"))
            thread.start()
            try:
                self.assertTrue(started.wait(timeout=2))
                self.assertEqual(self.client.post("/index").status_code, 409)
            finally:
                release.set()
                thread.join(timeout=5)
