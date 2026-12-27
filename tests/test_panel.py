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
  self.pupil=auth(self.post("accounts",{"role":"student","username":"U01"}).json()["key"])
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
   for h in [{},self.pupil]:
    self.assertIn(self.post("installer",{"code":code},h).status_code,(401,403))
   r=self.post("installer",{"code":code})
   self.assertIn("LabWatch-0.9.3.exe",r.headers["content-disposition"])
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
  for h in (self.agent,self.pupil):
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
 def test_two_roles_and_removal_of_team_chat(self):
  self.enroll()
  self.assertEqual(self.c.get("/api/team",headers=self.cur).status_code,404)
  self.assertEqual(self.post("team/messages",{"text":"nope"}).status_code,404)
  self.assertEqual(self.c.get("/api/accounts",headers=self.agent).status_code,401)
  self.assertEqual(self.post("accounts",{"username":"qa","role":"curator"},self.pupil).status_code,403)
  issued=self.post("accounts",{"username":"qa","role":"curator"},self.cur).json()
  other=auth(issued["key"])
  self.assertEqual(self.c.get("/api/accounts",headers=other).status_code,200)
  self.assertEqual(self.post("accounts/railway-admin/revoke").status_code,403)
  self.assertEqual(self.post("accounts/qa/revoke",h=other).status_code,403)
  self.assertEqual(self.post("accounts/qa/revoke").status_code,200)
  self.assertEqual(self.c.get("/api/state",headers=other).status_code,401)
  self.assertEqual(self.post("accounts/qa/rotate",h=self.cur).status_code,200)
  self.assertEqual(self.c.get("/api/state",headers=other).status_code,401)
 def test_own_loans_only(self):
  self.enroll();self.sample()
  self.post("checkout",{"device_id":"QA-01","borrower":"U01"})
  self.post("devices",{"id":"QA-02","label":"A","room":"QA"})
  self.post("checkout",{"device_id":"QA-02","borrower":"U02","manual_confirmed":True})
  d=self.c.get("/api/state",headers=self.pupil).json()
  self.assertEqual(set(d),{"staff","loans","theme","version"})
  self.assertEqual(d["staff"]["role"],"student")
  self.assertEqual([x["device_id"] for x in d["loans"]],["QA-01"])
  for path in ["accounts","ai/providers","software","dialogs","label/QA-01"]:
   self.assertEqual(self.c.get("/api/"+path,headers=self.pupil).status_code,403,path)
  for path,body in [("assistant",{"text":"hello"}),("return",{"device_id":"QA-01"}),("devices/QA-01/diagnose",{}),("devices/QA-01/rotate-token",{}),("accounts/alice/rotate",{}),("devices",{"id":"NEW","label":"x","room":"Y"})]:
   self.assertEqual(self.post(path,body,self.pupil).status_code,403,path)
  self.assertEqual(self.post("accounts",{"role":"admin","username":"S1"}).status_code,422)
  self.assertEqual(self.post("accounts",{"role":"curator","username":"u01"}).status_code,409)
 def test_themes_and_persistence(self):
  for color in ("dark","light","sakura","mint"):
   self.assertEqual(self.post("preferences",{"theme":color},self.cur).json()["theme"],color)
  self.assertEqual(self.post("preferences",{"theme":"sakura"},self.pupil).json()["theme"],"sakura")
  self.assertEqual(self.post("preferences",{"theme":"custom"},self.cur).status_code,422)
  for name in ("mint","sakura"):
   r=self.c.get("/static/ray-"+name+".webp")
   self.assertEqual(r.status_code,200)
   self.assertEqual(r.content[8:12],b"WEBP")
  self.assertEqual(self.state()["theme"],"light")
  with TestClient(build(self.env)) as c:
   self.assertEqual(c.get("/api/state",headers=self.cur).json()["theme"],"mint")
   self.assertEqual(c.get("/api/state",headers=self.pupil).json()["theme"],"sakura")
 def test_private_context_and_models(self):
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value
   res.status=200;res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   cfg={"provider":"SandBase","model":"deepseek/deepseek-v4-flash","key":secrets.token_urlsafe(34)}
   self.assertEqual(self.post("ai/configure",cfg,self.cur).status_code,200)
   self.app.state.models.advisor.last_request=0
   conn.reset_mock()
   r=self.post("assistant",{"text":"Q-for-test","external":True,"advisers":"all","remember":True},self.cur).json()
   self.assertTrue(r["ai"]);self.assertEqual(len(r["opinions"]),2)
   requests=[json.loads(a.args[2]) for a in conn.return_value.request.call_args_list]
   self.assertEqual(len(requests),3);self.assertEqual(requests[-1]["model"],cfg["model"])
   self.assertIn("opinions",requests[-1]["messages"][-1]["content"])
   self.assertEqual({x["model"] for x in requests[:-1]},set(self.state()["operators"]))
  id=r["thread_id"]
  self.assertNotIn(b"Q-for-test",bytes(self.s.db.execute("SELECT contents FROM conversations").fetchone()[0]))
  self.assertEqual(self.c.get("/api/dialogs/"+id,headers=self.adm).status_code,404)
  self.assertEqual(self.post("dialogs/"+id+"/delete").status_code,404)
  self.assertEqual(self.post("assistant",{"text":"more","thread_id":id},self.cur).status_code,200)
  self.assertEqual(len(self.c.get("/api/dialogs/"+id,headers=self.cur).json()["turns"]),2)
  self.assertEqual(self.post("dialogs/"+id+"/delete",h=self.cur).status_code,200)
  self.assertEqual(self.c.get("/api/dialogs",headers=self.cur).json()["dialogs"],[])
 def test_private_local_turn_stays_local(self):
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value
   res.status=200;res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   cfg={"provider":"SandBase","model":"test/model","key":secrets.token_urlsafe(34)}
   self.assertEqual(self.post("ai/configure",cfg,self.cur).status_code,200)
   self.app.state.models.advisor.last_request=0
   data=self.post("assistant",{"text":"local-private-123","remember":True},self.cur).json()
   self.assertTrue(self.post("assistant",{"text":"online","external":True,"thread_id":data["thread_id"]},self.cur).json()["ai"])
   self.assertNotIn("local-private-123",str(conn.return_value.request.call_args_list))
 def test_changed_device_binding_blocks_old_plan(self):
  self.enroll();self.sample()
  plan=self.post("assistant",{"text":"Установи Git на QA-01"},self.cur).json()["plan"]
  code=self.post("devices/QA-01/pair").json()["pair_code"]
  self.agent=auth(self.post("enroll",{"code":code},{}).json()["token"]);self.sample()
  self.assertEqual(self.post("software/"+plan["id"]+"/confirm",{},self.cur).status_code,409)
  self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
 def test_replacement_key_does_not_inherit_dialogs(self):
  r=self.post("assistant",{"text":"local", "remember":True},self.cur)
  thread=r.json()["thread_id"]
  new=auth(self.post("accounts/alice/rotate").json()["key"])
  self.assertEqual(self.c.get("/api/dialogs",headers=self.cur).status_code,401)
  self.assertFalse(self.c.get("/api/dialogs",headers=new).json()["dialogs"])
  self.assertEqual(self.c.get("/api/dialogs/"+thread,headers=new).status_code,404)
  self.assertEqual(self.post("assistant",{"text":"fresh","remember":True},new).status_code,200)
  self.assertNotIn("credential",str(self.c.get("/api/state",headers=new).json()))
 def test_group_diagnostics(self):
  self.enroll();self.sample()
  self.post("devices",{"id":"QA-02","label":"Другой","room":"Другой","pair":True})
  q={"text":"Проверь все ПК","external":True}
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   self.assertEqual(self.post("assistant",q,self.pupil).status_code,403)
   self.assertEqual(self.post("assistant",q|{"device_id":"QA-01"},self.cur).status_code,409)
   self.assertEqual(self.post("assistant",{"text":"Проверь кабинет Другой"},self.cur).json()["batch"]["skipped"],["QA-02"])
   batch=self.post("assistant",q,self.cur).json()["batch"]
   self.assertEqual(batch["targets"],["QA-01"])
   self.assertEqual(batch["skipped"],["QA-02"])
   self.assertEqual(self.post("assistant",q,self.cur).json()["batch"]["targets"],[])
   ack=self.sample().json()["diagnostic_id"]
   self.sample(diagnostic_id=ack,system_events={"disk":0,"crashes":0,"restarts":1})
   self.assertGreaterEqual(self.state()["devices"][0]["checked_at"],batch["requested"])
   conn.assert_not_called()
 def test_diagnostics_through_chat(self):
  self.enroll();self.sample()
  r=self.post("assistant",{"text":"Проверь QA-01","external":True},self.cur).json()
  self.assertEqual(r["check"],"QA-01")
  self.assertIn("diagnostic_id",self.sample().json())
  self.assertEqual(self.post("assistant",{"text":"Покажи ошибки QA-01"}).json()["device"],"QA-01")
 def test_remove_and_reuse(self):
  self.enroll();self.sample()
  old=self.agent
  path="devices/QA-01/remove"
  self.assertEqual(self.post(path,{},self.pupil).status_code,403)
  self.assertEqual(self.post("checkout",{"device_id":"QA-01","borrower":"U01"}).status_code,200)
  self.assertEqual(self.post(path,{},self.cur).status_code,409)
  self.assertEqual(self.post("return",{"device_id":"QA-01"}).status_code,200)
  self.assertEqual(self.post(path,{},self.cur).status_code,200)
  self.assertEqual(self.sample().status_code,401)
  self.assertEqual(self.state()["devices"],[])
  self.enroll()
  self.assertEqual(self.post("agent/QA-01/control",{},old).status_code,401)
  self.assertEqual(self.sample().status_code,200)
 def test_retirement_once(self):
  code=self.pair()
  cutoff=time.time()
  self.assertEqual(self.post("devices",{"id":"LATER","room":"A","label":"A","pair":True}).status_code,200)
  self.assertEqual(self.s.retire_before(cutoff),(1,0,1))
  self.assertEqual(self.post("enroll",{"code":code},{}).status_code,410)
  self.assertIsNone(self.s.retire_before(cutoff))
  self.assertEqual([d["id"] for d in self.state()["devices"]],["LATER"])
 def test_retirement_protects_active(self):
  self.enroll();self.sample()
  self.post("checkout",{"device_id":"QA-01","borrower":"U01"})
  self.assertEqual(self.s.retire_before(time.time()),(0,1,1))
  self.assertEqual(self.sample().status_code,200)
 def test_ai_quota_and_rapid_followup(self):
  self.assertEqual(self.post("ai/budget",{"cap":0},self.pupil).status_code,403)
  for value in (True,-1,5001,0.5):
   self.assertEqual(self.post("ai/budget",{"cap":value},self.cur).status_code,422)
  self.assertEqual(self.post("ai/budget",{"cap":3},self.cur).status_code,200)
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value
   res.status=200;res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   cfg={"provider":"SandBase","model":"test/model","key":secrets.token_urlsafe(34),"operators":[]}
   self.assertEqual(self.post("ai/configure",cfg,self.cur).status_code,200)
   ask=lambda:self.post("assistant",{"text":"question","external":True},self.cur).json()
   self.assertTrue(ask()["ai"]);self.assertTrue(ask()["ai"])
   failed=ask()
   self.assertFalse(failed["ai"]);self.assertIn("Лимит",failed["reason"])
   self.assertEqual(conn.call_count,3)
   with TestClient(build(self.env)) as client:
    state=client.get("/api/state",headers=self.cur).json()
    self.assertEqual((state["ai_used"],state["ai_limit"]),(3,3))
   self.post("ai/budget",{"cap":5},self.cur)
   self.assertTrue(ask()["ai"])
 def test_software_requests(self):
  self.enroll();self.sample()
  ans=self.post("assistant",{"text":"Установи VS Code на все ПК","external":True},self.cur).json()
  self.assertFalse(ans["ai"])
  path="software/"+ans["plan"]["id"]+"/confirm"
  self.assertEqual(self.post(path).status_code,409)
  self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
  self.assertEqual(self.post(path,{},self.pupil).status_code,403)
  self.assertEqual(self.post(path,{},self.cur).json()["count"],1)
  self.assertEqual(self.post(path,{},self.cur).status_code,409)
  items=self.post("agent/QA-01/apps",{},self.agent).json()["items"]
  self.assertEqual(items[0]["code"],"vscode");self.assertEqual(set(items[0]),{"id","code"})
  def post_status(state):
   return self.post("agent/QA-01/apps-result",{"id":items[0]["id"],"status":state},self.agent)
  self.assertEqual(post_status("finished").status_code,409)
  self.assertEqual(post_status("start").status_code,200)
  self.assertEqual(self.post("checkout",{"device_id":"QA-01","borrower":"U01","manual_confirmed":True}).status_code,409)
  self.assertEqual(post_status("finished").status_code,200)
  self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
 def test_exact_package_preview_and_cancellation(self):
  self.enroll();self.sample(agent_version="0.9.1")
  def order(name):
   return self.post("assistant",{"text":"Скачай "+name+" на QA-01","external":True},self.cur)
  with patch("labwatch.ai.http.client.HTTPSConnection") as network:
   self.assertEqual(order("App --silent").status_code,422)
   self.assertEqual(order("https://example.com/app").status_code,422)
   plan=order("Blender").json()["plan"]
   self.assertFalse(plan["manual"])
   start="software/"+plan["id"]
   self.assertEqual(self.post(start+"/dismiss",{},self.adm).status_code,409)
   self.assertEqual(self.post(start+"/dismiss",{},self.cur).status_code,200)
   self.assertEqual(self.post(start+"/confirm",{},self.cur).status_code,409)
   plan=order("Mozilla.Firefox").json()["plan"]
   self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
   start="software/"+plan["id"]+"/confirm"
   self.assertEqual(self.post(start,{},self.cur).status_code,200)
   self.assertEqual(self.post(start,{},self.cur).status_code,409)
   self.assertEqual(self.post("agent/QA-01/apps",{},self.agent).json()["items"][0]["code"],"id:Mozilla.Firefox")
   self.assertEqual(self.post("accounts/alice/revoke").status_code,200)
   self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
   network.assert_not_called()
 def test_no_external_call_during_diagnostics(self):
  self.enroll();self.sample(agent_version="0.9.1")
  with patch.object(self.app.state.models.advisor,"chat") as chat:
   for text in ["Какие ноутбуки готовы к выдаче?","Проверь все ПК","Статус QA-01"]:
    r=self.post("assistant",dict(text=text,external=True))
    self.assertEqual(r.status_code,200)
    self.assertFalse(r.json()["ai"])
   chat.assert_not_called()
 def test_manual_install_and_loan_guard(self):
  self.enroll();self.sample()
  def order(text):
   return self.post("assistant",{"text":text,"device_id":"QA-01"}).json()["plan"]
  r=order("Установи Пример")
  self.assertTrue(r["manual"])
  self.assertEqual(self.post("software/"+r["id"]+"/confirm").status_code,200)
  self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
  r=order("Установи Git")
  self.post("checkout",{"device_id":"QA-01","borrower":"U01"})
  self.assertEqual(self.post("software/"+r["id"]+"/confirm").status_code,409)
  self.assertEqual(self.post("assistant",{"text":"Установи Git на все ПК"}).status_code,409)
  self.assertEqual(self.post("assistant",{"text":"Установи https://invalid.example/"}).status_code,422)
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
    self.assertEqual(self.post(path,params if path=="ai/configure" else {},self.pupil).status_code,403)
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
 def test_model_response_tracks_active_connection_only(self):
  cfg={"provider":"SandBase","model":"test/model","key":secrets.token_urlsafe(34)}
  def restored():
   with TestClient(build(self.env)) as client:
    return client.get("/api/state",headers=self.adm).json()
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   response=conn.return_value.getresponse.return_value
   response.status=200
   response.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   self.assertEqual(self.post("ai/configure",cfg).status_code,200)
   stamp=self.state()["ai_checked_at"]
   self.assertIsNotNone(stamp)
   self.assertEqual(restored()["ai_checked_at"],stamp)
   self.assertEqual(conn.call_count,1)
   settings=self.app.state.models
   original=settings.advisor
   response.status=401
   settings.last_attempt=0
   self.assertEqual(self.post("ai/configure",cfg|{"key":secrets.token_urlsafe(34)}).status_code,502)
   self.assertEqual(self.state()["ai_checked_at"],stamp)
   settings.last_attempt=0
   self.assertEqual(self.post("ai/check").status_code,502)
   failure=self.state()["ai_failed_at"]
   self.assertIsNotNone(failure)
   self.assertIsNone(self.state()["ai_checked_at"])
   self.assertEqual(restored()["ai_failed_at"],failure)
   settings.record_response(original,{"ai":False,"reason":"local limit"})
   self.assertEqual(self.state()["ai_failed_at"],failure)
   response.status=200
   self.assertTrue(self.post("assistant",{"text":"Как дела?","external":True}).json()["ai"])
   self.assertIsNotNone(restored()["ai_checked_at"])
   self.assertIsNone(self.state()["ai_failed_at"])
   self.assertTrue(self.post("ai/disconnect").json()["ok"])
   settings.record_response(original,{"ai":True,"calls":1})
   self.assertIsNone(restored()["ai_checked_at"])
   self.assertIsNone(self.state()["ai_failed_at"])
 def test_chat_no_auto_actions(self):
  self.enroll();self.sample()
  self.post("checkout",{"device_id":"QA-01","borrower":"U-456"})
  with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
   res=conn.return_value.getresponse.return_value;res.status=200
   res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
   self.post("ai/configure",{"provider":"SandBase","model":"test/model","key":secrets.token_urlsafe(38)})
   self.app.state.models.advisor.last_request=0
   reply=self.post("assistant",{"text":"Проверь QA-01 и U-456","external":True,"device_id":"QA-01","history":["Заряд?"]},self.cur)
   self.assertTrue(reply.json()["ai"])
   data=conn.return_value.request.call_args.args[2].decode()
   for value in ("QA-01","U-456","Ноутбук QA","Личное сообщение","tools","railway-admin"):self.assertNotIn(value,data)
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
