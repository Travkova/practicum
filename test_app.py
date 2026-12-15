import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class TestDispatcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(app, "DB", tmp.name + "/test.db"))
        self.enterContext(
            patch.dict(
                "os.environ",
                DEMO="0",
                CONFIDENCE_THRESHOLD="0.7",
                TRAIN_FILE=str(app.ROOT / "data/train.tsv"),
            )
        )
        self.client = self.enterContext(TestClient(app.app))
        self.ticket = {
            "subject": "Оплата",
            "text": "  Двойное списание средств при оплате заказа\n",
        }
        self.decision = {
            "category": "other",
            "department": "delivery",
            "priority": "low",
            "author": "Тест",
        }

    def test_validation(self):
        for data in (
            {},
            {"text": ""},
            {"text": "  "},
            {"text": "!?"},
            {"subject": "Тема"},
            {"text": "а" * 10001},
            {"text": 123},
            None,
        ):
            with self.subTest(data=str(data)[:30]):
                response = self.client.post("/predict", json=data)
                self.assertEqual(response.status_code, 400)
                self.assertIn("текст", response.json()["detail"])
        self.assertEqual(
            self.client.post(
                "/tickets", content="{", headers={"Content-Type": "application/json"}
            ).status_code,
            400,
        )
        self.assertEqual(self.client.get("/tickets").json(), [])
        self.assertEqual(self.client.get("/tickets/99").status_code, 404)

    def test_history(self):
        for i in range(10):
            p = self.client.post("/predict", json=self.ticket).json()
            self.assertEqual(p["predicted_department"], "payments")
            self.assertEqual(p["predicted_priority"], "high")
            for k in ("confidence_department", "confidence_priority"):
                self.assertTrue(0 <= p[k] <= 1)
            url = f"/tickets/{p['request_id']}"
            values = (
                self.decision
                if i
                else dict(
                    self.decision,
                    department="payments",
                    category="payments",
                    priority="high",
                )
            )
            saved = self.client.put(url + "/decision", json=values).json()
            self.assertEqual(
                saved, self.client.put(url + "/decision", json=values).json()
            )
            self.assertEqual(
                self.client.put(
                    url + "/decision", json=dict(values, author="Другой")
                ).status_code,
                409,
            )
            self.assertEqual(self.client.post(url + "/predict").json(), p)
        with TestClient(app.app) as restarted:
            self.assertEqual(len(restarted.get("/tickets").json()), 10)
            item = restarted.get(url).json()
            self.assertEqual(item["prediction"], p)
            self.assertEqual(item["decision"], saved)
            self.assertEqual(item["text"], self.ticket["text"])
            self.assertEqual(item["decision"]["priority"], "low")
            self.assertTrue(saved["saved_at"] and p["timestamp"])

    def test_model_failure(self):
        self.assertEqual(
            self.client.post("/tickets", json=self.ticket).status_code, 201
        )
        with (
            patch.object(app.app.state, "model", None),
            self.assertLogs("uvicorn.error"),
        ):
            self.assertEqual(self.client.post("/tickets/1/predict").status_code, 503)
        self.assertEqual(app.query("SELECT ticket_id FROM errors"), [{"ticket_id": 1}])
        url = "/tickets/1/decision"
        self.assertEqual(
            self.client.put(url, json=dict(self.decision, priority="test")).status_code,
            400,
        )
        self.assertEqual(self.client.put(url, json=self.decision).status_code, 200)
        self.assertEqual(self.client.post("/tickets/1/predict").status_code, 409)

    def test_alert_and_review(self):
        for text in (
            "В профиле данные других клиентов",
            "Утечка данных",
            "Ни одному из пользователей не удаётся оформить заказ",
            "Массовый сбой оплаты",
        ):
            self.assertTrue(
                self.client.post("/predict", json={"text": text}).json()[
                    "critical_alert"
                ]
            )
        self.assertTrue(
            self.client.post("/predict", json={"text": "xyz"}).json()["needs_review"]
        )
