import os
import secrets
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from railway_entry import build, env_ai, data_dir

class RailwayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = secrets.token_urlsafe(36)
        self.env = {"LABWATCH_DATA_DIR": self.temp.name, "LABWATCH_ADMIN_KEY": self.key}

    def headers(self, key=None):
        return {"Authorization": "Bearer " + (key or self.key)}

    def test_isolation_and_persistence(self):
        with TestClient(build(self.env)) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertIn("form-action 'none'", client.get("/").headers["content-security-policy"])
            self.assertEqual(client.get("/api/state").status_code, 401)
            self.assertEqual(client.get("/api/state", headers=self.headers()).json()["demo"], False)
            res = client.post("/api/devices", headers=self.headers(), json={"id":"TEST01","room":"QA","label":"Test"})
            self.assertEqual(res.status_code, 200)
            token = res.json()["token"]
            self.assertEqual(client.get("/api/state", headers=self.headers()).status_code, 200)
            self.assertEqual(client.post("/api/devices", headers=self.headers(), json={"id":"TEST01","room":"QA","label":"Test"}).status_code, 409)
            self.assertEqual(client.get("/api/state", headers=self.headers()).status_code, 200)
            self.assertEqual(client.get("/api/state", headers=self.headers(token)).status_code, 401)
            self.assertEqual(client.post("/api/devices", headers=self.headers(token), json={"id":"TEST02","room":"QA","label":"Test"}).status_code, 401)
            self.assertEqual(client.post("/api/agent/TEST01/power", headers=self.headers(),json={"event_id":"test00001","kind":"suspending"}).status_code, 401)
            self.assertEqual(client.post("/api/agent/TEST01/power", headers=self.headers(token),json={"event_id":"test00001","kind":"suspending"}).status_code, 200)
            self.assertEqual(client.post("/api/sim",headers=self.headers(),json={"device_id":"TEST01","mode":"sleep"}).status_code,403)
        with TestClient(build(self.env)) as client:
            self.assertEqual(client.get("/api/state",headers=self.headers()).json()["devices"][0]["id"],"TEST01")
        new_key=secrets.token_urlsafe(36)
        with TestClient(build(self.env | {"LABWATCH_ADMIN_KEY":new_key})) as client:
            self.assertEqual(client.get("/api/state",headers=self.headers()).status_code,401)
            self.assertEqual(client.get("/api/state",headers=self.headers(new_key)).status_code,200)

    def test_requires_secret_and_volume(self):
        for key in ["", "weak", "A"*60]:
            with self.assertRaises(ValueError):build(self.env | {"LABWATCH_ADMIN_KEY":key})
        with self.assertRaises(ValueError):data_dir({"RAILWAY_PROJECT_ID":"test"})
        self.assertEqual(data_dir({"RAILWAY_VOLUME_MOUNT_PATH":"/data"}),Path("/data"))

    def test_sandbase(self):
        self.assertIsNone(env_ai({}))
        key = secrets.token_urlsafe(36)
        cfg = env_ai({"SANDBASE_API_KEY":key})
        self.assertEqual(cfg.endpoint, "https://api.sandbase.ai/v1/chat/completions")
        self.assertEqual(cfg.model, "google/gemini-2.5-flash-lite")
        self.assertNotIn(key, repr(cfg))
        with TestClient(build(self.env | {"SANDBASE_API_KEY":key})) as client:
            response=client.get("/api/state", headers=self.headers())
            self.assertEqual(response.json()["ai_provider"],"SandBase")
            self.assertNotIn(key,response.text)

if __name__=="__main__":unittest.main()
