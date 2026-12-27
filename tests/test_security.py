import os,tempfile,unittest,json,uuid
from pathlib import Path
from fastapi.testclient import TestClient
from labwatch.app import create_app
from labwatch.store import Store,Fault
from agent import load_managed_config,approved_action
ADMIN="bootstrap-demo-test"
def auth(token):return {"Authorization":"Bearer "+token}
def sample(cache=True):return {"sample_id":uuid.uuid4().hex,"cpu":14,"ram":40,"disk":20,"battery":80,"charging":True,"cache_ok":cache,"remediation_enabled":True}
class Access(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)/"pilot.db"
  self.app=create_app(self.p,ADMIN,background=False,demo=False,surface="staff")
  self.store=self.app.state.store
  self.cur=self.store.issue_staff("alice","curator")
  self.adm=self.store.issue_staff("bob","admin")
  self.ag=self.store.register("TEST-01","test","A")
  self.c=TestClient(self.app);self.c.__enter__()
  self.gateway=create_app(self.p,None,background=False,surface="agent")
  self.g=TestClient(self.gateway);self.g.__enter__()
 def tearDown(self):
  self.g.__exit__(None,None,None);self.c.__exit__(None,None,None);self.tmp.cleanup()
 def test_student_cannot_read_or_change(self):
  for index,token in enumerate(("", "invented-student-key", self.ag, ADMIN)):
   self.c.app.state.store.clock=lambda: 100000+index*901
   h=auth(token)
   self.assertEqual(self.c.get("/api/state",headers=h).status_code,401)
   self.assertEqual(self.c.post("/api/checkout",headers=h,json={"device_id":"TEST-01","borrower":"U-01"}).status_code,401)
   self.assertEqual(self.c.post("/api/devices",headers=h,json={"id":"TEST-02","label":"A","room":"A"}).status_code,401)
   self.assertEqual(self.c.post("/api/incidents/1/approve",headers=h,json={}).status_code,401)
 def test_curator_manages_fleet_but_cannot_enable_demo(self):
  h=auth(self.cur)
  self.assertEqual(self.c.get("/api/state",headers=h).json()["staff"],{"id":"alice","role":"curator"})
  self.assertEqual(self.c.post("/api/devices",headers=h,json={"id":"OTHER","label":"X","room":"A"}).status_code,200)
  self.assertEqual(self.c.post("/api/devices/TEST-01/rotate-token",headers=h).status_code,200)
  self.assertEqual(self.c.post("/api/sim",headers=h,json={"device_id":"TEST-01","mode":"normal"}).status_code,403)
 def test_gateway_no_panel_even_admin(self):
  for path in ("/","/static/app.js","/api/state","/health","/api/label/TEST-01"):
   self.assertEqual(self.g.get(path,headers=auth(self.adm)).status_code,404)
  self.assertEqual(self.g.post("/api/devices",headers=auth(self.adm),json={"id":"X","label":"X","room":"A"}).status_code,404)
  self.assertEqual(self.g.post("/api/incidents/1/approve",headers=auth(self.adm)).status_code,404)
 def test_agent_scope_and_staff_no_telemetry(self):
  p="/api/agent/TEST-01/telemetry"
  self.assertEqual(self.c.post(p,headers=auth(self.ag),json=sample()).status_code,404)
  for token in ("guess",self.cur,self.adm,ADMIN):
   self.assertEqual(self.g.post(p,headers=auth(token),json=sample()).status_code,401)
  self.assertEqual(self.g.post(p,headers=auth(self.ag),json=sample()).status_code,200)
  self.assertEqual(self.g.post("/api/agent/TEST-02/telemetry",headers=auth(self.ag),json=sample()).status_code,401)
 def test_curator_actions_attributed(self):
  self.g.post("/api/agent/TEST-01/telemetry",headers=auth(self.ag),json=sample())
  self.assertEqual(self.c.post("/api/checkout",headers=auth(self.cur),json={"device_id":"TEST-01","borrower":"U-01"}).status_code,200)
  state=self.c.get("/api/state",headers=auth(self.cur)).json()
  self.assertTrue(any(x["actor"]=="curator:alice" and x["event"]=="checkout" for x in state["audit"]))
  for secret in (self.cur,self.adm,self.ag):
   self.assertNotIn(secret,json.dumps(state))
 def test_curator_approval_only_and_gateway_result(self):
  p="/api/agent/TEST-01/telemetry"
  r=self.g.post(p,headers=auth(self.ag),json=sample(False))
  self.assertIsNone(r.json()["job"])
  inc=self.c.get("/api/state",headers=auth(self.cur)).json()["incidents"][0]["id"]
  r=self.c.post(f"/api/incidents/{inc}/approve",headers=auth(self.cur));self.assertEqual(r.status_code,200)
  job=self.g.post(p,headers=auth(self.ag),json=sample(False)).json()["job"]
  self.assertEqual(job["action"],"rebuild_own_cache")
  self.assertEqual(self.g.post("/api/agent/TEST-01/result",headers=auth(self.cur),json={"job_id":job["id"],"success":True,"detail":"test"}).status_code,401)
  self.assertTrue(any(x["actor"]=="curator:alice" and x["event"]=="recovery_approved" for x in self.store.snapshot()["audit"]))
 def test_staff_revoked_across_connections(self):
  self.store.revoke_staff("alice")
  self.assertEqual(self.c.get("/api/state",headers=auth(self.cur)).status_code,401)
  new=self.store.issue_staff("alice","curator",rotate=True)
  self.assertEqual(self.c.get("/api/state",headers=auth(new)).status_code,200)
  self.assertEqual(self.c.get("/api/state",headers=auth(self.cur)).status_code,401)
 def test_device_rotation_cancel_job_old_key(self):
  p="/api/agent/TEST-01/telemetry"
  self.g.post(p,headers=auth(self.ag),json=sample(False))
  inc=self.store.snapshot()["incidents"][0]["id"]
  self.c.post(f"/api/incidents/{inc}/approve",headers=auth(self.cur))
  new=self.c.post("/api/devices/TEST-01/rotate-token",headers=auth(self.adm)).json()["token"]
  self.assertEqual(self.g.post(p,headers=auth(self.ag),json=sample()).status_code,401)
  self.assertEqual(self.store.snapshot()["devices"][0]["state"],"unknown")
  self.assertEqual(self.g.post(p,headers=auth(new),json=sample(False)).status_code,200)
  self.assertEqual(self.store.snapshot()["incidents"][0]["job"]["status"],"cancelled")
 def test_request_size_limit_streamed(self):
  def chunks():
   for _ in range(20):yield b"x"*1024
  self.assertEqual(self.g.post("/api/agent/TEST-01/telemetry",headers=auth(self.ag),content=chunks()).status_code,413)
class Managed(unittest.TestCase):
 def test_secure_config_and_prohibited_overrides(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"agent-config.json";(Path(d)/"cache").mkdir()
   cfg={"device":"PC-01","server":"https://school.example:8443","token":"x"*43,"remediation_enabled":False,"custom_ca":False}
   p.write_text(json.dumps(cfg));loaded,cache,ca=load_managed_config(p)
   self.assertEqual(loaded,cfg);self.assertIsNone(ca)
   self.assertFalse(approved_action(cache,"rebuild_own_cache",False)[0])
   self.assertFalse(approved_action(cache,"terminal",True)[0])
   for invalid in [cfg|{"server":"http://127.0.0.1:8000"},cfg|{"device":"../bad"},cfg|{"token":"x"},cfg|{"arbitrary_command":"danger"},cfg|{"custom_ca":True}]:
    p.write_text(json.dumps(invalid))
    with self.assertRaises(ValueError):load_managed_config(p)
if __name__=="__main__":unittest.main()
