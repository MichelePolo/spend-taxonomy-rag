import importlib.util
import unittest

API_INSTALLED = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "httpx"))


@unittest.skipUnless(API_INSTALLED, "Installa extra api e gruppo dev per il test API")
class ApiTests(unittest.TestCase):
    def test_health_does_not_claim_model_readiness(self):
        from fastapi.testclient import TestClient

        from spend_rag.api import app

        with TestClient(app) as client:
            response = client.get("/health")
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["inference_loaded"])
            self.assertEqual(client.get("/capabilities").json()["rag"], "planned")
