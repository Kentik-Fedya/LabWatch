import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from labwatch.app import create_app
from test_labwatch import sample, Clock

class Workflows(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock=Clock()
        self.app=create_app(Path(self.tmp.name)/"qa.db","test-admin",demo=False,clock=self.clock,background=False)
        # use separate named staff token on the actual cloud surface
        self.key=self.app.state.store.issue_staff("qa-admin","admin")
        self.staff={"Authorization":"Bearer "+self.key}
        self.client=TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
        self.token=self.client.post("/api/devices",headers=self.staff,json={"id":"QA-01","label":"Test","room":"QA"}).json()["token"]
        self.agent={"Authorization":"Bearer "+self.token}

    def post(self,path,body=None,auth=None):
        return self.client.post(path,json=body or {},headers=self.staff if auth is None else auth)

    def state(self):
        return self.client.get("/api/state",headers=self.staff).json()

    def telemetry(self,**kwargs):
        self.clock.advance(10)
        return self.post("/api/agent/QA-01/telemetry",sample(**kwargs),self.agent)

    def loan(self,manual=False):
        return self.post("/api/checkout",{"device_id":"QA-01","borrower":"U-01","manual_confirmed":manual})

    def test_manual_loan_requires_explicit_confirmation_and_preserves_readiness(self):
        r=self.loan()
        self.assertEqual(r.status_code,409)
        self.assertIn("телеметрию",r.json()["detail"])
        self.assertEqual(self.loan(True).status_code,200)
        d=self.state()["devices"][0]
        self.assertTrue(d["issued"])
        self.assertEqual(d["state"],"unknown")
        self.assertIn("checkout_manual",[x["event"] for x in self.state()["audit"]])
        self.assertEqual(self.loan(True).status_code,409)
        ready=self.post("/api/readiness",{"room":"QA","required":1,"battery":0}).json()
        self.assertEqual(ready["confirmed"],0)
        self.assertEqual(self.post("/api/return",{"device_id":"QA-01"}).status_code,200)
        self.assertFalse(self.state()["devices"][0]["issued"])
        self.assertEqual(self.post("/api/return",{"device_id":"QA-01"}).status_code,409)

    def test_manual_loan_cannot_interrupt_recovery_and_agent_cannot_issue(self):
        self.telemetry(cache=False)
        i=self.state()["incidents"][0]["id"]
        self.assertEqual(self.post(f"/api/incidents/{i}/approve").status_code,200)
        self.assertEqual(self.loan(True).status_code,409)
        self.assertEqual(self.post("/api/checkout",{"device_id":"QA-01","borrower":"T","manual_confirmed":True},self.agent).status_code,401)

    def test_ram_battery_incidents_resolve_and_explain_without_ai(self):
        self.telemetry(ram=97,battery=15)
        state=self.state()
        active=[i for i in state["incidents"] if i["resolved"] is None]
        self.assertEqual({i["kind"] for i in active},{"ram","battery"})
        self.assertEqual(state["devices"][0]["state"],"attention")
        for i in active:
            r=self.post(f"/api/incidents/{i['id']}/explain").json()
            self.assertFalse(r["ai"])
            self.assertIn("Что проверить",r["text"])
            self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
        self.telemetry(ram=40,battery=60)
        self.assertEqual(self.state()["counts"]["incidents"],0)
        self.assertEqual(self.state()["devices"][0]["state"],"ready")

    def test_return_when_sleeping(self):
        self.telemetry()
        self.assertEqual(self.loan().status_code,200)
        self.assertEqual(self.post("/api/agent/QA-01/power",{"event_id":"test-suspend","kind":"suspending"},self.agent).status_code,200)
        self.assertTrue(self.state()["devices"][0]["issued"])
        self.assertEqual(self.post("/api/return",{"device_id":"QA-01"}).status_code,200)
        self.assertEqual(self.state()["devices"][0]["state"],"sleep_expected")
        self.assertFalse(self.state()["devices"][0]["issued"])

    def test_active_history_not_lost(self):
        # 301 synthetic historical rows, only inside this disposable database.
        with self.app.state.store.tx() as c:
            c.executemany("INSERT INTO loans(device_id,borrower,opened,returned) VALUES('QA-01','PAST',?,?)",[(n,n+1) for n in range(301)])
        self.telemetry()
        self.assertEqual(self.loan().status_code,200)
        loans=self.state()["loans"]
        self.assertEqual(len([x for x in loans if x["returned"] is None]),1)
        self.assertEqual(len(loans),301)
