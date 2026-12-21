"""Sleep-aware monitoring: no fabricated data, no permissions changes."""
from pathlib import Path
import tempfile,unittest,uuid,time
from unittest.mock import patch
from fastapi.testclient import TestClient
from labwatch.app import create_app
from labwatch.store import Store, SLEEP_GRACE, RESUME_GRACE
from agent import PowerMonitor
class Clock:
 def __init__(self):self.t=100000.0
 def __call__(self):return self.t
 def advance(self,n):self.t+=n
def auth(t):return {"Authorization":"Bearer "+t}
def sample(cache=True,**kw):return {"sample_id":uuid.uuid4().hex,"cpu":14,"ram":40,"disk":20,"battery":80,"charging":True,"cache_ok":cache,"remediation_enabled":True}|kw
class PowerTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)/"db";self.clock=Clock()
  self.app=create_app(self.p,None,clock=self.clock,background=False,surface="staff")
  self.store=self.app.state.store;self.staff=self.store.issue_staff("qa","admin")
  self.agent=self.store.register("PC-01","test","A")
  self.other=self.store.register("PC-02","test","A")
  self.c=TestClient(self.app);self.c.__enter__()
  self.g=TestClient(create_app(self.p,None,clock=self.clock,background=False,surface="agent"));self.g.__enter__()
  self.tel()
 def tearDown(self):
  self.g.__exit__(None,None,None);self.c.__exit__(None,None,None);self.tmp.cleanup()
 def tel(self,**kw):
  return self.g.post("/api/agent/PC-01/telemetry",headers=auth(self.agent),json=sample(**kw))
 def event(self,kind="suspending",token=None,event_id=None):
  return self.g.post("/api/agent/PC-01/power",headers=auth(token or self.agent),json={"event_id":event_id or uuid.uuid4().hex,"kind":kind})
 def state(self):return next(d for d in self.store.snapshot()["devices"] if d["id"]=="PC-01")
 def active(self):return [i for i in self.store.snapshot()["incidents"] if i["device_id"]=="PC-01" and i["resolved"] is None]
 def test_sleep_state_and_last_battery(self):
  self.assertEqual(self.event().status_code,200);self.clock.advance(60)
  d=self.state();self.assertEqual(d["state"],"sleep_expected");self.assertFalse(d["fresh"]);self.assertIsNone(d["battery"])
  self.assertEqual(d["last_battery"],80);self.assertEqual(d["last_seen"],100000)
  self.assertFalse(any(i["kind"]=="offline" for i in self.active()))
  self.assertEqual(self.store.readiness("A",1,30)["confirmed"],0)
 def test_resume_requires_fresh_sample(self):
  self.event();self.clock.advance(100);self.event("resumed");self.assertEqual(self.state()["state"],"waking")
  self.assertFalse(self.state()["fresh"]);self.tel(measured_at=self.clock());self.assertEqual(self.state()["state"],"ready")
 def test_sleep_grace_expires(self):
  self.event();self.clock.advance(SLEEP_GRACE+1)
  self.assertEqual(self.state()["state"],"offline");self.assertTrue(any(i["kind"]=="offline" for i in self.active()))
 def test_resume_grace_expires(self):
  self.event("resumed");self.clock.advance(RESUME_GRACE+1)
  self.assertEqual(self.state()["state"],"offline")
 def test_no_notification_is_unknown_not_sleep(self):
  self.clock.advance(31);self.assertEqual(self.state()["state"],"offline")
 def test_duplicate_does_not_extend(self):
  id=uuid.uuid4().hex
  self.event(event_id=id);first=self.state()["power_at"]
  self.clock.advance(200);self.assertTrue(self.event(event_id=id).json()["duplicate"])
  self.event();self.assertEqual(self.state()["power_at"],first)
 def test_old_telemetry_cannot_wake(self):
  self.event();self.clock.advance(120)
  self.assertEqual(self.tel(measured_at=self.clock()-100).status_code,409)
  self.assertEqual(self.state()["state"],"sleep_expected")
  self.tel(measured_at=self.clock());self.assertEqual(self.state()["state"],"ready")
 def test_sleep_cancels_approved_recovery(self):
  self.tel(cache_ok=False)
  inc=next(i for i in self.active() if i["kind"]=="cache")
  self.assertEqual(self.c.post(f"/api/incidents/{inc['id']}/approve",headers=auth(self.staff)).status_code,200)
  self.event()
  inc=next(i for i in self.active() if i["kind"]=="cache")
  self.assertEqual(inc["job"]["status"],"cancelled");self.assertFalse(inc["can_approve"])
  self.assertEqual(self.c.post(f"/api/incidents/{inc['id']}/approve",headers=auth(self.staff)).status_code,409)
  self.assertIsNone(self.tel(cache_ok=False).json()["job"])
 def test_auth_and_surface(self):
  for tok in ("invalid",self.staff,self.other):self.assertEqual(self.event(token=tok).status_code,401)
  self.assertEqual(self.c.post("/api/agent/PC-01/power",headers=auth(self.agent),json={"event_id":uuid.uuid4().hex,"kind":"suspending"}).status_code,404)
  self.assertEqual(self.event("shutdown").status_code,422)
  self.assertEqual(self.state()["state"],"ready")
 def test_token_rotation_clears_hint(self):
  self.event();self.store.rotate_device("PC-01")
  self.assertEqual(self.state()["state"],"unknown")
 def test_simulator_sleep_wake(self):
  self.store.seed_demo();self.store.set_sim("LAP-01","sleep")
  self.clock.advance(100);self.store.tick(True)
  d=next(x for x in self.store.snapshot()["devices"] if x["id"]=="LAP-01");self.assertEqual(d["state"],"sleep_expected")
  self.store.set_sim("LAP-01","wake");self.clock.advance(4);self.store.tick(True)
  d=next(x for x in self.store.snapshot()["devices"] if x["id"]=="LAP-01");self.assertEqual(d["state"],"ready")
class MonitorTests(unittest.TestCase):
 def test_events_interrupt_wait_and_expired_suspend_discarded(self):
  m=PowerMonitor()
  with patch("agent.time.time",return_value=100):
   m.note("suspending");self.assertTrue(m.signal.is_set())
  with patch("agent.time.time",return_value=500):
   self.assertIsNone(m.take())
   m.note("resumed");r=m.take();self.assertEqual(r["kind"],"resumed");self.assertFalse(m.signal.is_set())
 def test_newest_event_only(self):
  m=PowerMonitor()
  m.note("suspending");m.note("resumed");self.assertEqual(m.take()["kind"],"resumed")
 def test_duplicate_resume(self):
  m=PowerMonitor();m.note("resumed");m.take();m.note("resumed");self.assertIsNone(m.take())
if __name__=="__main__":unittest.main()
