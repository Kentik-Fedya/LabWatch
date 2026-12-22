import unittest,secrets,tempfile,time
from fastapi.testclient import TestClient
from railway_entry import build
from labwatch.accounts import retire_students
from labwatch.panel import ORIGIN

def auth(key):
    return {"Authorization":"Bearer "+key}

class Accounts(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        admin=secrets.token_urlsafe(36)
        self.root=auth(admin)
        self.app=build({"LABWATCH_ADMIN_KEY":admin,"LABWATCH_DATA_DIR":tmp.name})
        self.db=self.app.state.store
        self.client=TestClient(self.app,base_url=ORIGIN)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
    def post(self,path,data,headers=None):
        return self.client.post("/api/"+path,json=data,headers=headers if headers is not None else self.root)
    def create(self,uid,role):
        body=dict(username=uid,password=secrets.token_urlsafe(20))
        r=self.post("accounts",dict(**body,role=role,display="Тест"))
        self.assertEqual(r.json(),dict(id=uid,role=role))
        return body,auth(self.post("login",body,{}).json()["session"])
    def test_ten_curators(self):
        for i in range(10):
            creds,headers=self.create("mentor"+str(i),"curator")
            self.assertEqual(self.post("profile",{"display":"Имя"},headers).status_code,200)
            self.assertEqual(self.client.get("/api/state",headers=headers).json()["staff"]["display"],"Имя")
            self.assertEqual(self.post("assistant",{"text":"Что доступно?","remember":True},headers).status_code,200)
        self.post("logout",{},headers)
        self.assertEqual(self.client.get("/api/state",headers=headers).status_code,401)
    def test_retirement(self):
        a,h=self.create("child","student")
        self.assertEqual(self.post("profile",{"display":"test"},h).status_code,403)
        cutoff=time.time()
        _,fresh=self.create("newer","student")
        self.assertEqual(retire_students(self.db,cutoff),(1,1,1,1))
        self.assertIsNone(retire_students(self.db,cutoff))
        self.assertEqual(self.post("login",a,{}).status_code,401)
        self.assertEqual(self.client.get("/api/state",headers=h).status_code,401)
        self.assertEqual(self.client.get("/api/state",headers=fresh).status_code,200)
    def test_limits_and_revocation(self):
        a,h=self.create("qa","student")
        self.post("accounts/qa/revoke",{})
        self.assertEqual(self.client.get("/api/state",headers=h).status_code,401)
        for i in range(6):
            self.assertEqual(self.post("login",a,{}).status_code,401)
        self.assertEqual(self.post("login",a,{}).status_code,429)
    def test_stickers(self):
        for uid in ("WIN01","WIN02"):
            self.assertEqual(self.post("devices",dict(id=uid,label=uid,room="test")).status_code,200)
        self.assertEqual(self.db.db.execute("SELECT COUNT(DISTINCT code) FROM stickers").fetchone()[0],2)
        self.assertEqual(self.post("assistant",dict(device_id="WIN01",checked_at=time.time(),text="Анализ")).status_code,409)
        self.assertEqual(self.client.get("/api/state").status_code,401)
        self.assertEqual(self.client.get("/docs").status_code,404)

    def test_scoped_model_keys(self):
        from unittest.mock import patch
        from labwatch.assistant import ModelSettings
        keys=[secrets.token_urlsafe(34) for i in range(4)]
        models=self.app.state.models
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            res=conn.return_value.getresponse.return_value
            res.status=200
            res.read.return_value=b'{"choices":[{"message":{"content":"OK"}}]}'
            models.import_roles("role-test-1",keys)
            models.import_roles("role-test-1",keys)
            self.assertEqual(conn.call_count,4)
            self.assertTrue(all(k not in str(models.public) for k in keys))
            data=self.db.db.execute("SELECT value FROM model_settings").fetchone()[0]
            self.assertTrue(all(k.encode() not in data for k in keys))
            models=ModelSettings(self.db,None,self.root["Authorization"][7:])
            self.assertEqual(len(models.operators),2)
            models.advisor.chat({"question":"test"},models.operators)
            models.advisor.explain("disk","test",{})
            headers=[call.args[3]["Authorization"][7:] for call in conn.return_value.request.call_args_list[-4:]]
            self.assertEqual(headers[-2:],[keys[0],keys[3]])
            self.assertEqual(set(headers[:2]),set(keys[1:3]))
            self.assertTrue(self.db.is_internal_key(self.create("testrole","curator")[1]["Authorization"][7:]))

    def test_change_role_without_new_password(self):
        login,old=self.create("learner","student")
        _,staff=self.create("mentor","curator")
        endpoint="accounts/learner/role"
        for h in (old,staff):
            self.assertEqual(self.post(endpoint,{"role":"curator"},h).status_code,403)
        self.assertEqual(self.post("accounts/railway-admin/role",{"role":"director"}).status_code,403)
        self.post("devices",dict(id="D01",room="Lab",label="device"))
        for role in ["director","curator","student"]:
            r=self.post(endpoint,{"role":role})
            self.assertEqual(r.json(),{"id":"learner","role":role})
            self.assertEqual(self.client.get("/api/state",headers=old).status_code,401)
            old=auth(self.post("login",login,{}).json()["session"])
            state=self.client.get("/api/state",headers=old).json()
            self.assertEqual(state["staff"]["role"],role)
            if role=="director":
                self.assertEqual(state["rooms"]["Lab"]["total"],1)
                self.assertFalse({"loans","devices","reports","audit"} & set(state))
                for path in ("accounts","dialogs","label/D01","ai/providers"):
                    self.assertEqual(self.client.get("/api/"+path,headers=old).status_code,403)
                for path,data in [("assistant",{"text":"Test"}),("student/scan",{"code":"x"*24}),("devices/D01/pause",{})]:
                    self.assertEqual(self.post(path,data,old).status_code,403)
    def test_role_title_is_independent_of_access(self):
        login,h=self.create("mentor","curator")
        self.assertEqual(self.post("director-session",{},h).status_code,404)
        self.assertEqual(self.post("profile",dict(display="Тест",title="Директор"),h).status_code,200)
        state=self.client.get("/api/state",headers=h).json()
        self.assertEqual(state["staff"]["title"],"Директор")
        self.assertEqual(state["staff"]["role"],"curator")
        self.assertEqual(self.client.get("/api/accounts",headers=h).status_code,200)
        _,student=self.create("child","student")
        self.assertEqual(self.post("accounts/child/title",{"title":"Куратор"},student).status_code,403)
        self.assertEqual(self.post("accounts/child/title",{"title":"Куратор"}).status_code,200)
        self.assertEqual(self.client.get("/api/accounts",headers=student).status_code,403)
        self.assertEqual(self.post("accounts/mentor/title",{"title":"Завуч"}).status_code,200)
        self.assertEqual(self.client.get("/api/state",headers=h).json()["staff"]["title"],"Завуч")
        self.assertEqual(self.post("profile",dict(display="Тест",title=""),h).status_code,200)
        self.assertNotIn("title",self.client.get("/api/state",headers=h).json()["staff"])
