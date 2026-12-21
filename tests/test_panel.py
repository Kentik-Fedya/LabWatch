import json, tempfile, time, unittest, secrets, uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from railway_entry import build
from labwatch.panel import TRAILER, ORIGIN
from labwatch.store import Fault

def auth(k):return {"Authorization":"Bearer "+k}

class Panel(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  self.env={"LABWATCH_ADMIN_KEY":secrets.token_urlsafe(36),"LABWATCH_DATA_DIR":tmp.name}
  self.adm=auth(self.env["LABWATCH_ADMIN_KEY"])
  self.app=build(self.env)
  self.s=self.app.state.store
  self.cur=auth(self.s.issue_staff("alice","curator"))
  self.c=TestClient(self.app,base_url=ORIGIN)
  self.c.__enter__();self.addCleanup(self.c.__exit__,None,None,None)
 def post(self,path,b=None,h=None):
  return self.c.post("/api/"+path,json=b or {},headers=self.adm if h is None else h)
 def state(self):
  return self.c.get("/api/state",headers=self.adm).json()
 def pair(self):
  result=self.post("devices",{"id":"QA-01","label":"Ноутбук QA","room":"Тест","pair":True,"allow_repair":True})
  self.assertEqual(result.status_code,200)
  return result.json()["pair_code"]
 def enroll(self):
  result=self.post("enroll",{"code":self.pair()},{}).json()
  self.assertTrue(result["remediation_enabled"]);self.agent=auth(result["token"])
  self.assertEqual(result["device"],"QA-01")
 def sample(self,**changes):
  return self.post("agent/QA-01/telemetry",{"sample_id":uuid.uuid4().hex,"measured_at":time.time(),"cpu":20,"ram":42,"disk":37,"battery":80,"cache_ok":True,"agent_version":"0.7.0","remediation_enabled":True}|changes,self.agent)
 def test_one_file(self):
  code=self.pair()
  with patch("labwatch.panel.SETUP") as f:
   f.is_file.return_value=True;f.read_bytes.return_value=b"MZsigned-test-body"
   for h in [{},self.cur]:
    self.assertIn(self.post("installer",{"code":code},h).status_code,(401,403))
   r=self.post("installer",{"code":code})
   self.assertEqual(r.content,b"MZsigned-test-body"+TRAILER+code.encode())
   self.assertNotIn(self.env["LABWATCH_ADMIN_KEY"].encode(),r.content)
   self.assertIn("no-store",r.headers["cache-control"])
  self.assertNotIn(code,str(self.state()))
  self.assertEqual(self.post("enroll",{"code":code},{}).status_code,200)
  self.assertEqual(self.post("enroll",{"code":code},{}).status_code,410)
 def test_code_expires_and_replacement(self):
  code=self.pair()
  code2=self.post("devices/QA-01/pair").json()["pair_code"]
  self.assertEqual(self.post("enroll",{"code":code},{}).status_code,410)
  with self.s.tx() as c:c.execute("UPDATE enrollment SET expires=0")
  self.assertEqual(self.post("enroll",{"code":code2},{}).status_code,410)
 def test_pause_resume_detach(self):
  self.enroll()
  self.assertEqual(self.sample().status_code,200)
  for h in (self.agent,self.cur):
   for name in ("pause","detach","pair"):
    self.assertIn(self.post("devices/QA-01/"+name,{"paused":True} if name=="pause" else {},h).status_code,(401,403))
  self.assertTrue(self.post("devices/QA-01/pause",{"paused":True}).json()["paused"])
  self.assertTrue(self.sample(cpu=97).json()["paused"])
  self.assertIsNone(self.state()["devices"][0]["control_at"])
  self.assertTrue(self.post("agent/QA-01/control",{},self.agent).json()["paused"])
  self.assertIsNotNone(self.state()["devices"][0]["control_at"])
  self.assertEqual(self.state()["devices"][0]["state"],"paused")
  self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0],1)
  self.assertFalse(self.post("devices/QA-01/pause",{"paused":False}).json()["paused"])
  self.assertFalse(self.post("agent/QA-01/control",{},self.agent).json()["paused"])
  self.assertEqual(self.state()["devices"][0]["state"],"unknown")
  self.sample();self.assertEqual(self.state()["devices"][0]["state"],"ready")
  self.assertEqual(self.post("devices/QA-01/detach").status_code,200)
  self.assertEqual(self.sample().status_code,401)
 def test_repairing_device_is_not_a_new_connection(self):
  self.enroll();self.sample()
  self.assertFalse(self.state()["devices"][0]["pair_pending"])
  self.post("devices/QA-01/pair")
  d=self.state()["devices"][0]
  self.assertTrue(d["fresh"] and d["pair_pending"])
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   self.assertEqual(self.post("ai/configure",{"provider":"SandBase","model":"test/model","key":self.agent["Authorization"][7:]}).status_code,422)
   conn.assert_not_called()
 def test_midcycle_policy_only_acknowledges_actual_pause(self):
  self.enroll();self.sample()
  self.assertIsNotNone(self.state()["devices"][0]["paired_at"])
  self.post("devices/QA-01/diagnose")
  control="agent/QA-01/control"
  check=self.post(control,{"paused":False},self.agent).json()
  self.assertEqual(self.sample().json()["diagnostic_id"],check["diagnostic_id"])
  self.post("devices/QA-01/pause",{"paused":True})
  self.assertEqual(self.post(control,{"paused":False},self.agent).json(),{"paused":True})
  self.assertIsNone(self.state()["devices"][0]["control_at"])
  self.assertEqual(self.post(control,{"paused":True},self.agent).json(),{"paused":True})
  self.assertIsNotNone(self.state()["devices"][0]["control_at"])
  self.post("devices/QA-01/pause",{"paused":False})
  self.assertEqual(self.post(control,{"paused":True},self.agent).json(),{"paused":False})
  self.assertEqual(self.post(control,{"paused":False,"command":"extra"},self.agent).status_code,422)
  self.post("devices/QA-01/detach")
  self.assertEqual(self.post(control,{"paused":False},self.agent).status_code,401)
 def test_event_counters_and_check(self):
  self.enroll()
  self.assertEqual(self.sample(system_events={"raw":"unexpected"}).status_code,422)
  self.assertEqual(self.sample(system_events={"disk":-1}).status_code,422)
  self.sample()
  self.assertEqual(self.post("devices/QA-01/diagnose",h=self.cur).status_code,200)
  query=self.sample().json()["diagnostic_id"]
  self.assertEqual(self.post("devices/QA-01/diagnose").status_code,429)
  self.sample(diagnostic_id=query,system_events={"disk":2,"restarts":0,"crashes":None})
  state=self.state();d=state["devices"][0]
  self.assertFalse(d["checking"]);self.assertIsNotNone(d["checked_at"])
  self.assertEqual(state["incidents"][0]["kind"],"windows")
  self.assertEqual(d["system_events"]["disk"],2)
  self.assertFalse(state["incidents"][0]["can_approve"])
  self.sample(system_events={"disk":0,"restarts":0,"crashes":0})
  self.assertEqual(self.state()["counts"]["incidents"],0)
 def test_team(self):
  self.enroll()
  self.assertEqual(self.c.get("/api/team",headers=self.agent).status_code,401)
  self.assertEqual(self.post("team/members",{"username":"qa"},self.cur).status_code,403)
  issued=self.post("team/members",{"username":"qa"}).json()
  other=auth(issued["key"])
  self.assertEqual(self.post("team/messages",{"text":"Замер принят"},other).status_code,200)
  self.assertEqual(self.post("team/messages",{"text":issued["key"]}).status_code,422)
  team=self.c.get("/api/team",headers=self.cur).json()
  self.assertFalse(team["members"]);self.assertEqual(team["messages"][0]["sender"],"qa")
  self.assertEqual(self.post("team/members/railway-admin/revoke").status_code,403)
  self.assertEqual(self.post("team/members/qa/revoke").status_code,200)
  self.assertEqual(self.c.get("/api/team",headers=other).status_code,401)
 def test_local_summary_and_device_scope(self):
  self.enroll();self.sample(system_events={"disk":0,"restarts":1,"crashes":None})
  question={"device_id":"QA-01","text":"Что с ноутбуком?"}
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   self.assertEqual(self.post("assistant",question,self.agent).status_code,401)
   result=self.post("assistant",question,self.cur).json()
   self.assertFalse(result["ai"]);self.assertIn("CPU 20%",result["text"])
   self.assertIn("нет доступа",result["text"]);conn.assert_not_called()
   self.assertEqual(self.post("assistant",question|{"text":self.env["LABWATCH_ADMIN_KEY"]}).status_code,422)
   self.assertEqual(self.post("assistant",question|{"device_id":"NONE"}).status_code,404)
 def test_private_provider_setup_and_restart(self):
  key=secrets.token_urlsafe(38);params={"provider":"SandBase","model":"test/model","key":key}
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value
   res.status=200;res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   for path in ["ai/configure","ai/disconnect","ai/check"]:
    self.assertEqual(self.post(path,params if path=="ai/configure" else {},self.cur).status_code,403)
   conn.assert_not_called()
   self.assertEqual(self.post("ai/configure",params|{"provider":"https://untrusted.invalid"}).status_code,422)
   self.assertEqual(self.post("ai/configure",params|{"key":self.env["LABWATCH_ADMIN_KEY"]}).status_code,422)
   r=self.post("ai/configure",params)
   self.assertEqual(r.status_code,200,r.text)
   self.assertNotIn(key,r.text);self.assertNotIn(key,str(self.state()))
   self.assertEqual(conn.call_args.args[0],"api.sandbase.ai")
   self.assertNotIn(key,conn.return_value.request.call_args.args[2].decode())
   self.assertEqual(self.state()["ai_origin"],"panel")
   for f in Path(self.env["LABWATCH_DATA_DIR"]).glob("*"):
    if f.is_file():self.assertNotIn(key.encode(),f.read_bytes())
   with TestClient(build(self.env)) as client:
    self.assertEqual(client.get("/api/state",headers=self.adm).json()["ai_model"],"test/model")
   self.app.state.models.last_attempt=0;self.app.state.models.advisor.last_request=0
   res.status=401
   self.assertEqual(self.post("ai/configure",params|{"model":"bad"}).status_code,502)
   self.assertEqual(self.state()["ai_model"],"test/model")
   self.assertTrue(self.post("ai/disconnect").json()["ok"])
   self.assertIsNone(self.state()["ai_model"])
 def test_chat_no_auto_actions(self):
  self.enroll();self.sample()
  self.post("checkout",{"device_id":"QA-01","borrower":"U-456"})
  self.post("team/messages",{"text":"Личное сообщение"})
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value;res.status=200
   res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   self.post("ai/configure",{"provider":"SandBase","model":"test/model","key":secrets.token_urlsafe(38)})
   self.app.state.models.advisor.last_request=0
   reply=self.post("assistant",{"text":"Проверь QA-01 и U-456","external":True,"device_id":"QA-01","history":["Заряд?"]},self.cur)
   self.assertTrue(reply.json()["ai"])
   data=conn.return_value.request.call_args.args[2].decode()
   for value in ("QA-01","U-456","Ноутбук QA","Личное сообщение","tools","railway-admin"):self.assertNotIn(value,data)
   self.assertEqual(len(self.s.messages()),1)
   self.assertTrue(self.state()["devices"][0]["issued"])
 def test_probe_once(self):
  env=self.env|{"SANDBASE_API_KEY":secrets.token_urlsafe(32)}
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value;res.status=200
   res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   for _ in range(2):
    app=build(env)
    with TestClient(app):app.state.models.startup_check("one")
   self.assertEqual(conn.call_count,1)
if __name__=="__main__":unittest.main()
