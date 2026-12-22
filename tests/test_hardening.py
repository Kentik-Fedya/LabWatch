"""Regression tests for the 0.8.3 hardening pass: free chat, secret filter, retention."""
import hashlib
import json
import secrets
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from labwatch.assistant import SECRET, clean_message
from labwatch.store import Store, Fault
from railway_entry import build


def auth(k):
    return {"Authorization": "Bearer " + k}


class SecretFilter(unittest.TestCase):
    def test_credentials_blocked(self):
        for value in (
            secrets.token_urlsafe(36),
            secrets.token_urlsafe(32),
            "sk-" + "a1b2c3d4" * 6,
            "gsk_abcdefgh12345678",
            "LW-" + secrets.token_urlsafe(24),
            "Bearer abcdefghijklmnop1234",
            "api_key: 1234567890",
        ):
            with self.subTest(value=value[:6]), self.assertRaises(Fault):
                clean_message("вот " + value)

    def test_code_identifiers_allowed(self):
        for value in (
            hashlib.sha1(b"commit").hexdigest(),
            hashlib.sha256(b"commit").hexdigest(),
            str(uuid.uuid4()),
            "def compute_readiness_for_room(devices, required, battery):",
            "supercalifragilisticexpialidocious1234567890abc",
        ):
            with self.subTest(value=value[:12]):
                self.assertFalse(SECRET.search(value), value)
                self.assertEqual(clean_message(value), value)


class Retention(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = Store(self.tmp.name + "/t.sqlite3")
        self.addCleanup(self.s.close)

    def test_prune_bounds_audit_and_samples(self):
        now = time.time()
        with self.s.tx() as c:
            c.execute("INSERT INTO devices(id,label,room,kind,created) VALUES('A','A','R','real',?)", (now,))
            for sid, at in (("old", now - 2 * 86400), ("new", now - 60)):
                c.execute("INSERT INTO samples VALUES('A',?,?,1,1,1,1,0,1)", (sid, at))
            for at in (now - 200 * 86400, now - 179 * 86400, now - 60):
                c.execute("INSERT INTO audit(at,actor,event,device_id,detail) VALUES(?, 'x','y',NULL,'')", (at,))
        self.s.prune()
        with self.s.lock:
            samples = [r[0] for r in self.s.db.execute("SELECT sample_id FROM samples")]
            audits = self.s.db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
        self.assertEqual(samples, ["new"])
        self.assertEqual(audits, 2)


class FreeChat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = {"LABWATCH_ADMIN_KEY": secrets.token_urlsafe(36), "LABWATCH_DATA_DIR": tmp.name}
        self.app = build(self.env)
        self.store = self.app.state.store
        self.admin = auth(self.env["LABWATCH_ADMIN_KEY"])
        self.client = TestClient(self.app, base_url="https://labwatch-production.up.railway.app")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self._configure()

    def _configure(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = b'{"choices":[{"message":{"content":"OK"}}]}'
            body = {"provider": "SandBase", "model": "deepseek/deepseek-v4-flash",
                    "key": secrets.token_urlsafe(34), "operators": []}
            r = self.client.post("/api/ai/configure", json=body, headers=self.admin)
            self.assertEqual(r.status_code, 200, r.text)
        self.app.state.models.advisor.last_request = 0

    def _ask(self, text, content="OK", **extra):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
            r = self.client.post("/api/assistant", json={"text": text, "external": True, **extra}, headers=self.admin)
            sent = [json.loads(a.args[2]) for a in conn.return_value.request.call_args_list]
        return r, sent

    def test_question_length_window(self):
        r, _ = self._ask("x" * 3500)
        self.assertEqual(r.status_code, 200)
        r, _ = self._ask("x" * 3501)
        self.assertEqual(r.status_code, 422)

    def test_long_answer_not_truncated(self):
        r, _ = self._ask("расскажи подробно", content="A" * 5000)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["text"]), 5000)

    def test_chat_prompt_is_general_and_payload_allows_long_output(self):
        r, sent = self._ask("объясни, как работает HTTP")
        self.assertEqual(r.status_code, 200)
        payload = sent[-1]
        system = payload["messages"][0]["content"]
        self.assertIn("Markdown", system)
        self.assertNotIn("2–4 предложения", system)
        self.assertNotIn("Отвечай кратко", system)
        self.assertEqual(payload["max_tokens"], 4096)
        self.assertNotIn("tools", payload)

    def test_diagnostic_prompt_keeps_short_contract(self):
        from labwatch.ai import AIConfig, Advisor
        from labwatch.ai import DIAG_SYSTEM
        cfg = AIConfig("Test", "https://service.example.test/v1", "m", "k")
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode()
            Advisor(cfg).explain("cpu", "d", {"cpu": 95})
            payload = json.loads(conn.return_value.request.call_args.args[2])
        self.assertEqual(payload["max_tokens"], 1024)
        self.assertEqual(payload["messages"][0]["content"], DIAG_SYSTEM)

    def test_command_results_reach_model_context(self):
        pair = self.client.post("/api/devices", json={"id": "QA-01", "label": "QA", "room": "R", "pair": True}, headers=self.admin)
        code = pair.json()["pair_code"]
        token = self.client.post("/api/enroll", json={"code": code}).json()["token"]
        r = self.client.post("/api/agent/QA-01/telemetry", headers=auth(token), json={
            "sample_id": uuid.uuid4().hex, "measured_at": time.time(), "cpu": 20, "ram": 42,
            "disk": 37, "battery": 80, "cache_ok": True, "agent_version": "0.8.3",
            "remediation_enabled": True})
        self.assertEqual(r.status_code, 200, r.text)
        r, _ = self._ask("обсудим", remember=True)
        self.assertEqual(r.status_code, 200)
        thread_id = r.json()["thread_id"]
        self.client.post("/api/assistant", json={"text": "Проверь QA-01", "thread_id": thread_id, "remember": True}, headers=self.admin)
        r, sent = self._ask("а что это значит?", thread_id=thread_id)
        self.assertEqual(r.status_code, 200)
        context = json.loads(sent[-1]["messages"][-1]["content"])
        self.assertTrue(any(a["source"] == "Диагностика" for a in context.get("recent_actions", [])))

    def test_long_chat_body_with_history_is_accepted(self):
        r = self.client.post("/api/assistant", json={
            "text": "я" * 3500, "history": ["я" * 3500] * 4}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/devices", json={
            "id": "QA-99", "label": "x" * 20000, "room": "R"}, headers=self.admin)
        self.assertEqual(r.status_code, 413)

    def test_extended_telemetry_round_trip_and_reset(self):
        pair = self.client.post("/api/devices", json={"id": "QA-07", "label": "QA 7", "room": "R", "pair": True}, headers=self.admin)
        token = self.client.post("/api/enroll", json={"code": pair.json()["pair_code"]}).json()["token"]
        payload = {"sample_id": uuid.uuid4().hex, "measured_at": time.time(), "cpu": 20, "ram": 40,
                   "disk": 50, "cache_ok": True, "agent_version": "0.8.3",
                   "windows_version": "Windows 11 Pro (24H2) 26100", "uptime": 7200,
                   "network": True, "software": ["Git", "Visual Studio Code"]}
        r = self.client.post("/api/agent/QA-07/telemetry", json=payload, headers=auth(token))
        self.assertEqual(r.status_code, 200, r.text)
        d = next(x for x in self.client.get("/api/state", headers=self.admin).json()["devices"] if x["id"] == "QA-07")
        self.assertEqual(d["windows_version"], "Windows 11 Pro (24H2) 26100")
        self.assertEqual(d["uptime"], 7200)
        self.assertTrue(d["network"])
        self.assertEqual(d["software"], ["Git", "Visual Studio Code"])
        r = self.client.post("/api/agent/QA-07/telemetry", json=payload | {"uptime": -1}, headers=auth(token))
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/agent/QA-07/telemetry", json=payload | {"windows_version": "<script>"}, headers=auth(token))
        self.assertEqual(r.status_code, 422)
        self.client.post("/api/devices/QA-07/rotate-token", json={}, headers=self.admin)
        d = next(x for x in self.client.get("/api/state", headers=self.admin).json()["devices"] if x["id"] == "QA-07")
        self.assertIsNone(d["windows_version"])
        self.assertIsNone(d["software"])
        self.assertIsNone(d["network"])

    def test_wrong_provider_error_is_actionable_and_hides_key(self):
        from labwatch.ai import AIConfig, Advisor
        key = "sk-" + "b" * 40
        cfg = AIConfig("DeepSeek", "https://api.deepseek.com", "deepseek-v4-flash", key)
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 401
            out = Advisor(cfg).explain("cpu", "d", {"cpu": 95})
        self.assertFalse(out["ai"])
        self.assertIn("SandBase", out["text"])
        self.assertIn("DeepSeek", out["text"])
        self.assertNotIn(key, out["text"])

    def test_deepseek_defaults_offer_pro_and_v32(self):
        from labwatch.assistant import operators_for
        from labwatch.ai import AIConfig
        cfg = AIConfig("DeepSeek", "https://api.deepseek.com", "deepseek-v4-flash", "test-key-123")
        self.assertEqual(operators_for(cfg), ["deepseek-v4-pro", "deepseek-v3.2"])
        cfg = AIConfig("DeepSeek", "https://api.deepseek.com", "deepseek-v4-pro", "test-key-123")
        self.assertEqual(operators_for(cfg), ["deepseek-v3.2"])

    def test_device_edit_renames_and_moves_only_with_staff(self):
        r = self.client.post("/api/devices", json={"id": "QA-08", "label": "Old", "room": "A"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/devices/QA-08/edit", json={"label": "New name", "room": "B"}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        d = next(x for x in self.client.get("/api/state", headers=self.admin).json()["devices"] if x["id"] == "QA-08")
        self.assertEqual((d["label"], d["room"]), ("New name", "B"))
        self.assertEqual(self.client.post("/api/devices/QA-08/edit", json={"label": " ", "room": "B"}, headers=self.admin).status_code, 422)
        self.assertEqual(self.client.post("/api/devices/QA-08/edit", json={"label": "X", "room": "B"}).status_code, 401)
        self.assertEqual(self.client.post("/api/devices/QA-99/edit", json={"label": "X", "room": "B"}, headers=self.admin).status_code, 404)

    def test_unknown_incident_explain_is_404(self):
        r = self.client.post("/api/incidents/99999/explain", json={}, headers=self.admin)
        self.assertEqual(r.status_code, 404)


if __name__ == "__main__":
    unittest.main()
