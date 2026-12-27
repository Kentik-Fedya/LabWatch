import base64, secrets, tempfile, unittest, uuid
from unittest.mock import patch
from fastapi.testclient import TestClient
from railway_entry import build

def auth(key):return {"Authorization":"Bearer "+key}
def upload(name,data):return {"name":name,"data":base64.b64encode(data).decode()}

class Materials(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        key=secrets.token_urlsafe(36)
        self.admin=auth(key)
        app=build(dict(LABWATCH_DATA_DIR=tmp.name,LABWATCH_ADMIN_KEY=key))
        self.store=app.state.store
        self.http=TestClient(app)
        self.http.__enter__()
        self.addCleanup(self.http.__exit__,None,None,None)
        self.cur=auth(self.store.issue_staff("alice","curator"))
        self.student=auth(self.post("accounts",{"role":"student","username":"Sam"}).json()["key"])
        self.agents={}
        self.register("PC-01")
        self.base=dict(folder="Математика 8",target="все ПК",files=[])

    def register(self,device,version="0.9.1"):
        h=auth(self.store.register(device,device,"А"))
        self.agents[device]=h
        data=dict(sample_id=uuid.uuid4().hex,cpu=4,ram=20,disk=10,cache_ok=True,agent_version=version)
        self.assertEqual(self.post("agent/"+device+"/telemetry",data,h).status_code,200)

    def post(self,path,data=None,h=None):
        return self.http.post("/api/"+path,json=data or {},headers=h if h is not None else self.admin)

    def pending(self,pc):
        return self.post("agent/"+pc+"/control",{},self.agents[pc]).json().get("lesson")

    def test_confirm_once_for_forty_two(self):
        for i in range(2,43):self.register("PC-%02d"%i)
        data=("Практика\n"*4200).encode()
        b=self.base|{"files":[upload("Задачи.txt",data)]}
        with patch("labwatch.ai.http.client.HTTPSConnection") as net:
            plan=self.post("materials",b).json()
            self.assertEqual(len(plan["targets"]),42)
            lid=plan["id"]
            path="materials/"+lid+"/confirm"
            self.assertIsNone(self.pending("PC-01"))
            self.assertEqual(self.post(path,{},self.cur).status_code,409)
            self.assertEqual(self.post(path).status_code,200)
            self.assertEqual(self.post(path).status_code,409)
            self.register("EXTRA")
            self.assertIsNone(self.pending("EXTRA"))
            for pc in plan["targets"]:
                self.assertEqual(self.pending(pc),lid)
                def pull(**kw):
                    return self.post("agent/"+pc+"/materials",dict(lesson=lid,**kw),self.agents[pc]).json()
                self.assertEqual(pull()["files"],plan["files"])
                received=b""
                while len(received)<len(data):
                    part=pull(index=0,offset=len(received))
                    received+=base64.b64decode(part["data"])
                self.assertEqual(received,data)
                self.assertTrue(pull(result="saved")["ok"])
                self.assertIsNone(self.pending(pc))
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM handouts").fetchone()[0],0)
            statuses=self.http.get("/api/materials",headers=self.admin).json()["items"]
            self.assertEqual(sum(x["state"]=="saved" for x in statuses),42)
            net.assert_not_called()

    def test_permissions_and_names(self):
        for h,expected in [({},401),(self.student,403),(self.agents["PC-01"],401)]:
            self.assertEqual(self.post("materials",self.base,h).status_code,expected)
            self.assertEqual(self.http.get("/api/materials",headers=h).status_code,expected)
        for folder in ["..","test/abc","CON.txt","x.", "a:b","NUL", "ab\\x"]:
            self.assertEqual(self.post("materials",self.base|dict(folder=folder)).status_code,422)
        for filename in ["ab.exe","x.lnk","a.bat","a.exe.pdf","x.html","a.docm","класс/1.txt"]:
            r=self.post("materials",self.base|{"files":[upload(filename,b"MZ")]})
            self.assertEqual(r.status_code,422)
        f=[upload("test.txt",b"txt"),upload("Test.TXT",b"other")]
        self.assertEqual(self.post("materials",self.base|dict(files=f)).status_code,422)

    def test_no_unconfirmed_access_or_other_device(self):
        self.register("PC-02")
        self.register("OLD","0.9.0")
        plan=self.post("materials",self.base|dict(target="PC-01,OLD")).json()
        self.assertEqual(plan["excluded"],["OLD"])
        lid=plan["id"]
        url="agent/PC-01/materials"
        data={"lesson":lid}
        self.assertEqual(self.post(url,data,self.agents["PC-01"]).status_code,409)
        self.assertEqual(self.post("materials/"+lid+"/confirm").status_code,200)
        self.assertEqual(self.post(url,data,self.agents["PC-02"]).status_code,401)
        self.assertEqual(self.post("agent/PC-02/materials",data,self.agents["PC-02"]).status_code,409)
        self.post("devices/PC-01/pause",{"paused":True})
        self.assertIsNone(self.pending("PC-01"))
        self.assertEqual(self.post(url,data,self.agents["PC-01"]).status_code,409)

    def test_expiry_cancellation_and_rebinding(self):
        now=self.store.clock()
        self.store.clock=lambda:now
        def preview():return "materials/"+self.post("materials",self.base).json()["id"]
        p=preview()
        self.assertEqual(self.post(p+"/cancel").status_code,200)
        self.assertEqual(self.post(p+"/confirm").status_code,409)
        p=preview()
        now+=301
        self.assertEqual(self.post(p+"/confirm").status_code,409)
        p=preview()
        self.store.rotate_device("PC-01")
        self.assertEqual(self.post(p+"/confirm").status_code,409)

    def test_agent_request_is_not_a_package(self):
        for text in ["Обнови агента на всех ПК","Установи драйвер на PC-01"]:
            self.assertEqual(self.post("assistant",dict(text=text,external=True)).status_code,409)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM workplans").fetchone()[0],0)
