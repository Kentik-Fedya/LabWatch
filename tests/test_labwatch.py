import os, tempfile, unittest, uuid, json
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from labwatch.app import create_app
from labwatch.ai import Advisor, AIConfig
from labwatch.store import Store, ACTION, Fault
from agent import rebuild_cache, cache_ok, approved_action, valid_endpoint

class Clock:
 def __init__(self):self.t=100000.0
 def __call__(self):return self.t
 def advance(self,n):self.t+=n

def sample(cpu=20,cache=True,battery=85,enable=True,**kw):
 return {"sample_id":uuid.uuid4().hex,"cpu":cpu,"ram":40,"disk":30,"battery":battery,"charging":False,"cache_ok":cache,"remediation_enabled":enable}|kw

class API(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.clock=Clock()
  self.app=create_app(Path(self.tmp.name)/"test.sqlite","admin-secret",demo=True,clock=self.clock,background=False)
  self.c=TestClient(self.app); self.c.__enter__();self.admin={"Authorization":"Bearer admin-secret"}
  self.s=self.app.state.store
 def tearDown(self):
  self.c.__exit__(None,None,None);self.tmp.cleanup()
 def state(self):return self.c.get("/api/state",headers=self.admin).json()
 def post(self,path,b=None,headers=None):return self.c.post(path,json={} if b is None else b,headers=self.admin if headers is None else headers)
 def reg(self,id="REAL-1"):
  r=self.post("/api/devices",{"id":id,"label":"Test","room":"Кабинет B"})
  self.assertEqual(r.status_code,200,r.text);return {"Authorization":"Bearer "+r.json()["token"]}
 def tel(self,auth,id="REAL-1",s=None):return self.post(f"/api/agent/{id}/telemetry",s or sample(),auth)
 def inc(self,id,kind):
  return next(i for i in self.state()["incidents"] if i["device_id"]==id and i["kind"]==kind and i["resolved"] is None)
 def test_capacity_roundtrip(self):
  auth=self.reg()
  def device():return next(d for d in self.state()["devices"] if d["id"]=="REAL-1")
  values=dict(ram_total=8<<30,ram_available=3<<30,disk_total=256<<30,disk_free=0)
  for bad in (dict(ram_total=1),dict(disk_free=2),dict(ram_total=1,ram_available=2),
              dict(disk_total=0,disk_free=0),dict(ram_total=8,ram_available=False)):
   self.assertEqual(self.tel(auth,s=sample(**bad)).status_code,422)
  self.assertEqual(self.tel(auth,s=sample(**values)).status_code,200)
  d=device()
  self.assertEqual({k:d[k] for k in values},values)
  self.clock.advance(180)
  self.assertTrue(all(device()[k] is None for k in values))
  self.assertEqual(self.tel(auth,s=sample()).status_code,200)
  self.assertTrue(all(device()[k] is None for k in values))
  self.assertEqual(device()["ram"],40)
 def test_01_demo_exact(self):
  self.assertEqual(self.state()["counts"],{"total":6,"ready":3,"issued":1,"incidents":2})
 def test_02_unauthorized_and_privacy(self):
  self.assertEqual(self.c.get("/api/state").status_code,401)
  self.assertEqual(self.post("/api/checkout",{"device_id":"LAP-01","borrower":"U-001"},{"Authorization":"Bearer wrong"}).status_code,401)
  for d in self.state()["devices"]:self.assertNotIn("token_hash",d)
 def test_03_readiness(self):
  r=self.post("/api/readiness",{"room":"Кабинет A","required":4,"battery":30}).json()
  self.assertEqual((r["confirmed"],r["deficit"]),(3,1))
  self.assertIn("LAP-03",[x["id"] for x in r["excluded"]])
 def test_04_checkout_return(self):
  b={"device_id":"LAP-01","borrower":"U-001"}
  self.assertEqual(self.post("/api/checkout",b).status_code,200)
  self.assertEqual(self.post("/api/checkout",b).status_code,409)
  self.assertEqual(self.post("/api/checkout",{"device_id":"LAP-04","borrower":"U-002"}).status_code,409)
  self.assertEqual(self.post("/api/return",{"device_id":"LAP-01"}).status_code,200)
  self.assertEqual(self.post("/api/return",{"device_id":"LAP-01"}).status_code,409)
 def test_05_registration_token_scope(self):
  a=self.reg();b=self.reg("REAL-2")
  self.assertEqual(self.tel(a).status_code,200)
  self.assertEqual(self.tel(b,"REAL-1").status_code,401)
  self.assertEqual(self.tel(a,"LAP-01").status_code,401)
  self.assertEqual(self.c.get("/api/state",headers=a).status_code,401)
  self.assertEqual(self.post("/api/devices",{"id":"REAL-1","label":"t","room":"x"}).status_code,409)
 def test_06_bad_values_and_duplicate(self):
  a=self.reg();s=sample(cpu=91)
  self.assertEqual(self.tel(a,s=sample(cpu=101)).status_code,422)
  self.assertEqual(self.tel(a,s=s).json()["duplicate"],False)
  self.assertEqual(self.tel(a,s=s).json()["duplicate"],True)
  self.assertFalse(any(i["device_id"]=="REAL-1" for i in self.state()["incidents"]))
 def test_07_cpu_hysteresis(self):
  a=self.reg()
  for k in range(2):
   self.tel(a,s=sample(cpu=96));self.clock.advance(10)
  self.assertFalse(any(i["kind"]=="cpu" for i in self.state()["incidents"]))
  self.tel(a,s=sample(cpu=96));self.inc("REAL-1","cpu")
  self.clock.advance(10);self.tel(a,s=sample(cpu=75));self.inc("REAL-1","cpu")
  self.clock.advance(10);self.tel(a,s=sample(cpu=76))
  self.assertFalse(any(i["kind"]=="cpu" and i["resolved"] is None for i in self.state()["incidents"]))
 def test_08_offline_then_recovery(self):
  a=self.reg();self.tel(a);self.clock.advance(31);self.s.tick(False)
  self.inc("REAL-1","offline")
  d=next(x for x in self.state()["devices"] if x["id"]=="REAL-1")
  self.assertIsNone(d["cpu"]);self.assertEqual(d["state"],"offline")
  self.tel(a);self.assertFalse(any(i["device_id"]=="REAL-1" and i["kind"]=="offline" and i["resolved"] is None for i in self.state()["incidents"]))
 def test_09_sim_recovery(self):
  i=self.inc("LAP-05","cache");r=self.post(f"/api/incidents/{i['id']}/approve")
  self.assertEqual(r.status_code,200)
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
  self.clock.advance(10);self.s.tick(True)
  i=next(x for x in self.state()["incidents"] if x["id"]==i["id"])
  self.assertIsNotNone(i["resolved"]);self.assertEqual(i["job"]["status"],"succeeded")
 def test_10_real_recovery_requires_approval_and_verification(self):
  a=self.reg();b=self.reg("REAL-2")
  self.assertIsNone(self.tel(a,s=sample(cache=False)).json()["job"])
  i=self.inc("REAL-1","cache");job=self.post(f"/api/incidents/{i['id']}/approve").json()["job_id"]
  self.clock.advance(10);j=self.tel(a,s=sample(cache=False)).json()["job"];self.assertEqual(j,{"id":job,"action":ACTION})
  self.assertEqual(self.post("/api/agent/REAL-2/result",{"job_id":job,"success":True,"detail":"spoof"},b).status_code,404)
  self.assertEqual(self.post("/api/agent/REAL-1/result",{"job_id":job,"success":True,"detail":"own cache"},a).status_code,200)
  self.assertEqual(self.inc("REAL-1","cache")["job"]["status"],"verify")
  self.clock.advance(10);self.tel(a,s=sample(cache=True))
  i=next(x for x in self.state()["incidents"] if x["id"]==i["id"])
  self.assertEqual(i["job"]["status"],"succeeded");self.assertIsNotNone(i["resolved"])
 def test_11_disabled_and_unsupported_recovery(self):
  a=self.reg();self.tel(a,s=sample(cache=False,enable=False));i=self.inc("REAL-1","cache")
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
  i=self.inc("LAP-04","offline");self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
 def test_12_job_blocked_while_issued(self):
  a=self.reg();self.tel(a)
  self.assertEqual(self.post("/api/checkout",{"device_id":"REAL-1","borrower":"U-123"}).status_code,200)
  self.clock.advance(10);self.tel(a,s=sample(cache=False));i=self.inc("REAL-1","cache")
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
 def test_13_timeout_escalation(self):
  a=self.reg();self.tel(a,s=sample(cache=False));i=self.inc("REAL-1","cache")
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,200)
  self.clock.advance(91);self.s.tick(False)
  i=self.inc("REAL-1","cache")
  self.assertEqual(i["job"]["status"],"failed");self.assertTrue(i["human"])
 def test_14_escalate_rejects_repair(self):
  i=self.inc("LAP-05","cache")
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/escalate").status_code,200)
  self.assertEqual(self.post(f"/api/incidents/{i['id']}/approve").status_code,409)
 def test_15_qr_and_sim_guard(self):
  r=self.c.get("/api/label/LAP-01",headers=self.admin)
  self.assertEqual(r.status_code,200);self.assertIn("image/svg+xml",r.headers["content-type"]);self.assertIn(b"<svg",r.content)
  self.reg();self.assertEqual(self.post("/api/sim",{"device_id":"REAL-1","mode":"offline"}).status_code,403)
 def test_16_ai_default_no_network(self):
  i=self.inc("LAP-05","cache")
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   r=self.post(f"/api/incidents/{i['id']}/explain").json()
   conn.assert_not_called()
  self.assertFalse(r["ai"]);self.assertEqual(r["source"],"Правила LabWatch")
 def test_17_route_payload_scope(self):
  a=self.reg()
  self.assertEqual(self.tel(a,s=sample(extraneous="private")).status_code,422)
  self.assertEqual(self.post("/api/readiness",{"room":"x","required":0,"battery":30}).status_code,422)

 def test_22_static_ui(self):
  r=self.c.get("/")
  self.assertEqual(r.status_code,200);self.assertIn("LabWatch",r.text)
  self.assertIn("script-src 'self'",r.headers["Content-Security-Policy"])
  for path in ("/static/app.js","/static/style.css"):
   self.assertEqual(self.c.get(path).status_code,200)
 def test_23_model_request_privacy(self):
  i=self.inc("LAP-05","cache")
  cfg=AIConfig("Test","https://api.example.test/v1","test-model","fake-key-123456")
  self.app.state.models.advisor=Advisor(cfg)
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   self.assertEqual(self.state()["ai_model"],"test-model")
   self.assertNotIn(cfg.api_key,str(self.state()))
   conn.assert_not_called()
   self.assertEqual(self.post(f"/api/incidents/{i['id']}/explain",headers={}).status_code,401)
   conn.assert_not_called()
   response=conn.return_value.getresponse.return_value
   response.status=200
   response.read.return_value=b'{"choices":[{"message":{"content":"Test explanation"}}]}'
   result=self.post(f"/api/incidents/{i['id']}/explain").json()
   self.assertTrue(result["ai"]);self.assertEqual(result["text"],"Test explanation")
   request=conn.return_value.request.call_args.args
   self.assertEqual(request[:2],("POST","/v1/chat/completions"))
   payload=json.loads(request[2])
   user_prompt=json.loads(payload["messages"][1]["content"])
   self.assertEqual(set(user_prompt),{"type","observed_metrics","known_explanation"})
   self.assertNotIn("LAP-05",request[2].decode())
   self.assertNotIn("tools",payload)
   self.assertNotIn(cfg.api_key,request[2].decode())
   self.assertEqual(request[3]["Authorization"],"Bearer "+cfg.api_key)
   self.assertFalse(payload["stream"])
 def test_24_missing_battery_excluded(self):
  a=self.reg();self.tel(a,s=sample(battery=None))
  r=self.post("/api/readiness",{"room":"Кабинет B","required":1,"battery":30}).json()
  self.assertEqual(r["confirmed"],0)
  self.assertEqual(r["excluded"][0]["reason"],"Заряд не подтверждён")

class AgentSafety(unittest.TestCase):
 def test_18_cache_only(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);user=root/"personal.txt";user.write_text("unchanged")
   self.assertTrue(rebuild_cache(root));self.assertTrue(cache_ok(root))
   (root/"agent-cache.json").write_text("broken")
   self.assertFalse(cache_ok(root));self.assertFalse(approved_action(root,"shell",True)[0]);self.assertFalse(approved_action(root,ACTION,False)[0])
   self.assertTrue(approved_action(root,ACTION,True)[0]);self.assertTrue(cache_ok(root));self.assertEqual(user.read_text(),"unchanged")
 def test_19_network_policy(self):
  self.assertTrue(valid_endpoint("http://127.0.0.1:8000"))
  self.assertTrue(valid_endpoint("https://lab.example.test"))
  self.assertFalse(valid_endpoint("http://192.168.1.1:8000"))
  self.assertFalse(valid_endpoint("https://user:pass@lab.example.test"))
  self.assertFalse(valid_endpoint("http://localhost:8000/other"))
 def test_20_persistence(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"db";s=Store(p);s.seed_demo();s.close()
   t=Store(p)
   self.assertEqual(t.snapshot()["counts"]["total"],6);self.assertEqual(t.snapshot()["counts"]["issued"],1);t.close()
 def test_21_ai_fallback_error(self):
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   conn.return_value.request.side_effect=OSError("no model")
   r=Advisor(AIConfig("Test","https://api.example.test/v1","m","fake-key-123456")).explain("cache","diagnosis",{"cpu":1})
   self.assertFalse(r["ai"]);self.assertEqual(conn.call_args.args,("api.example.test",))
   self.assertEqual(conn.call_args.kwargs["port"],443)

if __name__=="__main__":unittest.main()
