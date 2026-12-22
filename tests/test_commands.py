"""Audited owner-only PowerShell commands and extended hardware telemetry."""
import json
import secrets
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient

from railway_entry import build


def auth(k):
    return {"Authorization": "Bearer " + k}


class CommandsAndHealth(unittest.TestCase):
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
        self.pupil = auth(self.client.post("/api/accounts", json={
            "username": "U01", "role": "student"}, headers=self.admin).json()["key"])
        self.enroll("QA-01")

    def enroll(self, device, version="0.8.4"):
        pair = self.client.post("/api/devices", json={
            "id": device, "label": device, "room": "R", "pair": True, "allow_repair": True},
            headers=self.admin).json()
        self.agent = auth(self.client.post("/api/enroll", json={"code": pair["pair_code"]}).json()["token"])
        r = self.telemetry(device, agent_version=version)
        self.assertEqual(r.status_code, 200, r.text)
        self.token = self.agent

    def telemetry(self, device="QA-01", token=None, **extra):
        payload = {"sample_id": uuid.uuid4().hex, "measured_at": time.time(), "cpu": 20, "ram": 40,
                   "disk": 50, "battery": 80, "charging": True, "cache_ok": True,
                   "agent_version": "0.8.4", "remediation_enabled": True} | extra
        return self.client.post(f"/api/agent/{device}/telemetry", json=payload, headers=token or self.agent)

    def queue(self, text="Get-Service LabWatchHealth", token=None):
        return self.client.post("/api/devices/QA-01/command", json={"text": text}, headers=token or self.admin)

    def control(self):
        return self.client.post("/api/agent/QA-01/control", json={"paused": False}, headers=self.agent)

    def result(self, cid, code=0, output="", error="", truncated=False):
        return self.client.post("/api/agent/QA-01/command-result", json={
            "id": cid, "exit_code": code, "output": output, "error": error, "truncated": truncated},
            headers=self.agent)

    def test_command_round_trip_and_audit(self):
        r = self.queue()
        self.assertEqual(r.status_code, 200, r.text)
        cid = r.json()["id"]
        control = self.control().json()
        self.assertEqual(control["command"], {"id": cid, "text": "Get-Service LabWatchHealth"})
        self.assertNotIn("command", self.control().json())
        self.assertEqual(self.result(cid, 0, "Status : Running").json()["status"], "done")
        self.assertTrue(self.result(cid, 0, "ignored").json()["duplicate"])
        rows = self.client.get("/api/devices/QA-01/commands", headers=self.admin).json()["commands"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["status"], rows[0]["exit_code"], rows[0]["output"]), ("done", 0, "Status : Running"))
        with self.store.lock:
            events = [r["event"] for r in self.store.db.execute("SELECT event FROM audit ORDER BY id")]
        for name in ("command_queued", "command_started", "command_result"):
            self.assertIn(name, events)
        self.assertEqual(self.queue("exit 1").status_code,422)
        failed = self.queue("Get-Date").json()["id"]
        self.control()
        self.assertEqual(self.result(failed, 7, "bad").json()["status"], "failed")
        row = self.client.get("/api/devices/QA-01/commands", headers=self.admin).json()["commands"][0]
        self.assertEqual((row["status"], row["error"]), ("failed", "Код выхода 7"))

    def test_role_and_validation_boundaries(self):
        for method, path, body in (
            ("post", "/api/devices/QA-01/command", {"text": "whoami"}),
            ("get", "/api/devices/QA-01/commands", None),
            ("post", "/api/commands/" + "a" * 32 + "/cancel", {}),
        ):
            kwargs = {"headers": self.pupil}
            if body is not None:
                kwargs["json"] = body
            self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 403, path)
            kwargs = {"headers": self.agent}
            if body is not None:
                kwargs["json"] = body
            self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 401, path)
        self.assertEqual(self.queue("").status_code, 422)
        self.assertEqual(self.queue("x" * 4001).status_code, 422)
        self.assertEqual(self.queue("bad\x00command").status_code, 422)
        self.assertEqual(self.result("a" * 32).status_code, 404)
        self.assertEqual(self.result("a" * 32, output="x" * 8001).status_code, 422)

    def test_requires_fresh_supported_unpaused_agent(self):
        self.client.post("/api/devices/QA-01/pause", json={"paused": True}, headers=self.admin)
        self.assertEqual(self.queue().status_code, 409)
        self.client.post("/api/devices/QA-01/pause", json={"paused": False}, headers=self.admin)
        self.telemetry()
        first = self.queue()
        self.assertEqual(first.status_code, 200)
        # A second command cannot overtake the active one.
        self.assertEqual(self.queue("whoami").status_code, 409)
        self.client.post("/api/commands/{}/cancel".format(first.json()["id"]), json={}, headers=self.admin)
        with self.store.tx() as c:
            c.execute("UPDATE devices SET last_seen=? WHERE id='QA-01'", (time.time() - 120,))
        self.assertEqual(self.queue("whoami").status_code, 409)
        self.enroll("OLD-01", version="0.8.3")
        r = self.client.post("/api/devices/OLD-01/command", json={"text": "whoami"}, headers=self.admin)
        self.assertEqual(r.status_code, 409)
        self.assertIn("0.8.4", r.json()["detail"])

    def test_cancel_expire_and_revoke_cancel_commands(self):
        cid = self.queue().json()["id"]
        self.assertEqual(self.client.post(f"/api/commands/{cid}/cancel", json={}, headers=self.admin).status_code, 200)
        self.assertEqual(self.client.post(f"/api/commands/{cid}/cancel", json={}, headers=self.admin).status_code, 409)
        self.assertNotIn("command", self.control().json())
        self.assertEqual(self.result(cid, 0, "late").status_code, 409)
        late = self.queue().json()["id"]
        self.store.clock = lambda: time.time() + 100
        self.assertNotIn("command", self.control().json())
        rows = self.client.get("/api/devices/QA-01/commands", headers=self.admin).json()["commands"]
        self.assertEqual(next(x for x in rows if x["id"] == late)["status"], "expired")
        self.store.clock = time.time
        self.telemetry()
        running = self.queue().json()["id"]
        self.assertEqual(self.control().json()["command"]["id"], running)
        self.assertEqual(self.client.post("/api/devices/QA-01/detach", json={}, headers=self.admin).status_code, 200)
        self.assertEqual(self.result(running, 0, "late").status_code, 401)
        self.assertEqual(self.client.post("/api/devices/QA-01/command", json={"text": "whoami"}, headers=self.admin).status_code, 409)

    def test_retention_prunes_commands(self):
        cid = self.queue().json()["id"]
        with self.store.tx() as c:
            c.execute("UPDATE commands SET updated=? WHERE id=?", (time.time() - 8 * 86400, cid))
        self.store.prune()
        with self.store.lock:
            self.assertIsNone(self.store.db.execute("SELECT 1 FROM commands WHERE id=?", (cid,)).fetchone())

    def test_disk_health_temperature_and_readiness(self):
        r = self.telemetry(temperature=56.4, disk_health="warning")
        self.assertEqual(r.status_code, 200, r.text)
        d = self.client.get("/api/state", headers=self.admin).json()["devices"][0]
        self.assertEqual((d["temperature"], d["disk_health"]), (56.4, "warning"))
        self.assertIn("SMART", d["readiness_reason"])
        self.assertEqual(self.client.post("/api/checkout", json={
            "device_id": "QA-01", "borrower": "U01"}, headers=self.admin).status_code, 409)
        for bad in ({"temperature": -1}, {"temperature": 130}, {"disk_health": "broken"}):
            self.assertEqual(self.telemetry(**bad).status_code, 422, bad)
        self.telemetry(temperature=42, disk_health="healthy")
        self.client.post("/api/devices/QA-01/rotate-token", json={}, headers=self.admin)
        d = self.client.get("/api/state", headers=self.admin).json()["devices"][0]
        self.assertIsNone(d["temperature"])
        self.assertIsNone(d["disk_health"])

    def test_command_context_for_ai_is_masked(self):
        key = "sk-" + "a" * 40
        cid = self.queue().json()["id"]
        self.control()
        self.result(cid, 0, "ok " + key)
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res = conn.return_value.getresponse.return_value
            res.status = 200
            res.read.return_value = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode()
            self.assertEqual(self.client.post("/api/ai/configure", json={
                "provider": "SandBase", "model": "deepseek/deepseek-v4-flash",
                "key": secrets.token_urlsafe(34)}, headers=self.admin).status_code, 200)
            self.app.state.models.advisor.last_request = 0
            r = self.client.post("/api/assistant", json={
                "text": "что вернула команда?", "device_id": "QA-01", "external": True}, headers=self.admin)
            self.assertEqual(r.status_code, 200, r.text)
            payload = json.loads(conn.return_value.request.call_args.args[2])
        text = str(payload)
        self.assertIn("recent_commands", text)
        self.assertNotIn("ok ", text)
        self.assertNotIn("Get-Service",text)
        self.assertNotIn(key, text)
        local = self.client.post("/api/assistant", json={
            "text": "что вернула команда?", "device_id": "QA-01"}, headers=self.admin).json()
        self.assertIn("Последняя команда: done", local["text"])
        self.assertNotIn(key, local["text"])
