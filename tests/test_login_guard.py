import secrets, sqlite3, tempfile, unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from fastapi.testclient import TestClient
from railway_entry import build
from labwatch.login_guard import WINDOW, LIMIT
from labwatch.store import digest

class Upgrade(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.key=secrets.token_urlsafe(40)
        self.env=dict(LABWATCH_DATA_DIR=tmp.name,LABWATCH_ADMIN_KEY=self.key)
        self.now=100000
        self.admin={"Authorization":"Bearer "+self.key}
        self.restart()

    def restart(self):
        if hasattr(self,'client'):self.client.__exit__(None,None,None)
        self.app=build(self.env)
        self.store=self.app.state.store
        self.store.clock=lambda:self.now
        self.client=TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):self.client.__exit__(None,None,None)

    def state(self,h):return self.client.get("/api/state",headers=h)

    def test_key_lock_survives_restart_and_does_not_extend(self):
        for n in range(LIMIT):
            h={"Authorization":"Bearer test-"+str(n),"X-Forwarded-For":"192.0.2."+str(n)}
            self.assertEqual(self.state(h).status_code,401)
        self.restart()
        r=self.state(self.admin)
        self.assertEqual((r.status_code,r.headers["retry-after"]),(429,"900"))
        self.assertEqual(self.state(self.admin|{"X-Real-IP":"192.0.2.55"}).status_code,200)
        self.now+=WINDOW-1
        self.assertEqual(self.state(self.admin).headers["retry-after"],"1")
        self.now+=1
        self.assertEqual(self.state(self.admin).status_code,200)

    def test_password_case_and_shared_network(self):
        def login(user,pw):
            return self.client.post("/api/login",json=dict(username=user,password=pw))
        pw=secrets.token_urlsafe(16)
        for uid in ("test1","test2"):
            self.assertEqual(self.client.post("/api/accounts",headers=self.admin,json=dict(username=uid,password=pw,display=uid,role="student")).status_code,200)
        for n in range(LIMIT):
            self.assertEqual(login("Test1" if n%2 else "test1","wrong").status_code,401)
            self.now+=10
        self.assertEqual(login("test2",pw).status_code,200)
        self.assertEqual(login("TEST1",pw).status_code,429)
        self.now+=WINDOW-11
        self.assertEqual(login("test1",pw).status_code,429)
        self.now+=1
        self.assertEqual(login("test1",pw).status_code,200)
        self.assertEqual(self.state(self.admin).status_code,200)

    def test_legacy_roles_and_snapshot(self):
        token=secrets.token_urlsafe(30)
        with self.store.tx() as c:
            c.execute("CREATE TABLE directors(owner TEXT PRIMARY KEY)")
            c.execute("INSERT INTO directors VALUES ('old')")
            c.execute("INSERT INTO staff VALUES ('old','curator',?,1)",(digest(token),))
            c.execute("INSERT INTO preferences VALUES ('old','green')")
            c.execute("INSERT INTO sessions VALUES (?,?,?,?)",(digest("oldsession"),"old",digest(token),self.now+100))
        self.restart()
        path=self.folder/"pilot.before-0.9.2.sqlite3"
        self.assertEqual(path.stat().st_mode & 0o077,0)
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute("SELECT owner FROM directors").fetchone()[0],"old")
        self.assertEqual(self.state({"Authorization":"Bearer oldsession"}).status_code,401)
        state=self.state({"Authorization":"Bearer "+token}).json()
        self.assertEqual((state["staff"]["role"],state["theme"]),("student","light"))
        self.assertNotIn("devices",state)
        old=path.stat().st_mtime_ns
        self.restart()
        self.assertEqual(path.stat().st_mtime_ns,old)

    def test_failed_copy_prevents_start(self):
        with patch("railway_entry.os.replace",side_effect=OSError("disk")),patch("railway_entry.configure_admin") as migrate:
            with self.assertRaises(OSError):build(self.env)
            migrate.assert_not_called()
        self.assertFalse(list(self.folder.glob(".snapshot-*")))
