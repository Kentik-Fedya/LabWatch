import time,uuid,unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import test_panel as fixture
from labwatch.lending import sticker

class Lending(unittest.TestCase):
    setUp=fixture.Panel.setUp
    sample=fixture.Panel.sample
    pair=fixture.Panel.pair
    enroll=fixture.Panel.enroll
    post=fixture.Panel.post
    state=fixture.Panel.state

    def ready(self):
        self.enroll()
        self.assertEqual(self.sample(agent_version="0.8.5").status_code,200)
        return {"code":sticker(self.s,"QA-01")}

    def student(self,path,b,h=None):
        return self.post("student/"+path,b,h or self.pupil)

    def test_mobile(self):
        b=self.ready()
        self.assertEqual(self.student("scan",b).json(),{"device_id":"QA-01"})
        self.assertFalse(self.state()["loans"])
        loan=self.student("take",b).json()["loan_id"]
        self.assertEqual(self.state()["loans"][0]["borrower"],"U01")
        self.assertEqual(self.student("return",{"loan_id":loan}).status_code,200)
        self.assertIsNotNone(self.state()["loans"][0]["returned"])

    def test_sticker(self):
        b=self.ready()
        with patch("reportlab.graphics.barcode.qr.QrCodeWidget",wraps=__import__("reportlab.graphics.barcode.qr",fromlist=["QrCodeWidget"]).QrCodeWidget) as qr:
            r=self.c.get("/api/label/QA-01",headers=self.cur)
            self.assertEqual(r.status_code,200)
            qr.assert_called_once_with(fixture.ORIGIN+"/#take="+b["code"])
        self.assertNotIn(b["code"],str(self.state()))
        self.post("devices/QA-01/remove")
        self.assertNotEqual(b,self.ready())
        self.assertEqual(self.student("take",b).status_code,404)

    def test_boundaries(self):
        b=self.ready()
        for path in ["take","scan"]:
            self.assertEqual(self.student(path,b,self.cur).status_code,403)
            self.assertEqual(self.post("student/"+path,b,{}).status_code,401)
            self.assertEqual(self.student(path,{"code":"x"*24}).status_code,404)
            self.assertEqual(self.student(path,{"code":"QA-01"}).status_code,422)
            self.assertEqual(self.student(path,b|{"borrower":"U02"}).status_code,422)

    def test_report_and_hold(self):
        code=self.ready()
        loan={"loan_id":self.student("take",code).json()["loan_id"]}
        for bad in ["  ","x"*801]:
            self.assertEqual(self.student("problem",loan|{"text":bad}).status_code,422)
        self.assertEqual(self.student("problem",loan|{"text":"сломана клавиша"}).status_code,200)
        report=self.state()["reports"][0]
        self.assertEqual(report["borrower"],"U01")
        self.assertNotIn("reports",self.c.get("/api/state",headers=self.pupil).json())
        self.student("return",loan)
        self.assertEqual(self.student("take",code).status_code,409)
        path=f"reports/{report['id']}/resolve"
        self.assertEqual(self.post(path,{},self.pupil).status_code,403)
        self.assertEqual(self.post(path).status_code,200)
        self.assertEqual(self.post(path).status_code,404)
        self.assertEqual(self.student("take",code).status_code,200)

    def test_foreign_or_stale(self):
        b=self.ready()
        other=fixture.auth(self.post("accounts",{"role":"student","username":"U02"}).json()["key"])
        loan={"loan_id":self.student("take",b).json()["loan_id"]}
        for path,data in [("return",loan),("problem",loan|{"text":"test"})]:
            self.assertEqual(self.student(path,data,other).status_code,409)
        self.assertEqual(self.student("return",loan).status_code,200)
        self.assertEqual(self.student("take",b).status_code,200)
        self.assertEqual(self.student("return",loan).status_code,409)
        self.assertEqual(self.state()["counts"]["issued"],1)

    def test_unready(self):
        b=self.ready()
        for data in [dict(battery=2),dict(disk=99),dict(ram=98),dict(cache_ok=False)]:
            self.sample(**data)
            self.assertEqual(self.student("take",b).status_code,409)

    def test_race(self):
        b=self.ready()
        with ThreadPoolExecutor(12) as pool:
            codes=list(pool.map(lambda _:self.student("take",b).status_code,range(42)))
        self.assertEqual(codes.count(200),1)
        self.assertEqual(codes.count(409),41)

    def test_class(self):
        batch=[]
        for i in range(42):
            device=f"PC-{i:02}"
            user=fixture.auth(self.post("accounts",{"role":"student","username":f"U-{i}"}).json()["key"])
            tok=self.post("devices",dict(id=device,label=device,room="A")).json()["token"]
            batch.append((user,{"code":sticker(self.s,device)},device,tok))
        for _,_,device,tok in batch:
            data=dict(sample_id=uuid.uuid4().hex,measured_at=time.time(),cpu=20,ram=40,disk=27,battery=80,cache_ok=True,agent_version="0.8.5")
            self.assertEqual(self.post(f"agent/{device}/telemetry",data,fixture.auth(tok)).status_code,200)
        with ThreadPoolExecutor(12) as pool:
            loans=list(pool.map(lambda x:self.student("take",x[1],x[0]).json()["loan_id"],batch))
            self.assertEqual(self.state()["counts"]["issued"],42)
            results=list(pool.map(lambda x:self.student("return",{"loan_id":x[0]},x[1][0]).status_code,zip(loans,batch)))
            self.assertEqual(results,[200]*42)
            self.assertEqual(self.state()["counts"]["issued"],0)

    def test_update(self):
        b=self.ready()
        q={"text":"Обнови VS Code на QA-01"}
        plan=self.post("assistant",q).json()["plan"]
        self.assertFalse(self.post("agent/QA-01/apps",{},self.agent).json()["items"])
        self.assertEqual(self.post("software/"+plan["id"]+"/confirm").status_code,200)
        item=self.post("agent/QA-01/apps",{},self.agent).json()["items"][0]
        self.assertEqual(item["code"],"upgrade-vscode")
        self.student("take",b)
        self.assertEqual(self.post("agent/QA-01/apps-result",dict(id=item["id"],status="start"),self.agent).status_code,409)

    def test_old_agent(self):
        self.enroll();self.sample()
        self.assertEqual(self.post("assistant",{"text":"Обнови Git на QA-01"}).status_code,409)

    def test_repair(self):
        self.ready();self.sample(cache_ok=False)
        reply=self.post("assistant",{"text":"Исправь ошибки на QA-01"}).json()
        self.assertTrue(reply["incidents"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],0)
        self.assertEqual(self.post("incidents/%s/approve"%reply["incidents"][0],{},self.cur).status_code,200)

    def test_curator_stale(self):
        b=self.ready()
        loan={"loan_id":self.student("take",b).json()["loan_id"]}
        self.student("return",loan)
        self.student("take",b)
        self.assertEqual(self.post("return",loan|{"device_id":"QA-01"}).status_code,409)
        self.assertEqual(self.state()["counts"]["issued"],1)

    def test_same_person_two_devices(self):
        b=self.ready()
        self.assertEqual(self.student("take",b).status_code,200)
        self.post("devices",dict(id="SECOND",label="Second",room="A"))
        self.assertEqual(self.student("take",{"code":sticker(self.s,"SECOND")}).status_code,409)

    def test_report_limit(self):
        loan=self.student("take",self.ready()).json()["loan_id"]
        for n in range(11):
            self.assertEqual(self.student("problem",dict(loan_id=loan,text=str(n))).status_code,200 if n<10 else 429)
        self.assertEqual(len(self.state()["reports"]),10)

    def test_no_repeated_offline_writes(self):
        self.ready()
        with self.s.tx() as c:c.execute("UPDATE devices SET last_seen=1")
        self.state()
        before=self.s.db.total_changes
        self.state()
        self.assertEqual(self.s.db.total_changes,before)

    def test_scoped_chat_rejects_broader_software_targets(self):
        self.ready()
        for target in ["все ПК","кабинет Тест","QA-02","QA-01, QA-02"]:
            for verb in ["Установи","Обнови"]:
                result=self.post("assistant",{"text":f"{verb} Git на {target}","device_id":"QA-01"})
                self.assertEqual(result.status_code,409,target)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM workplans").fetchone()[0],0)
        result=self.post("assistant",{"text":"Обнови Git на QA-01","device_id":"QA-01"})
        self.assertEqual(result.json()["plan"]["targets"],["QA-01"])

    def test_offline_background_does_not_repeat_writes(self):
        self.ready()
        with self.s.tx() as c:c.execute("UPDATE devices SET last_seen=1")
        self.s.tick(False)
        changes=self.s.db.total_changes
        for _ in range(10):self.s.tick(False)
        self.assertEqual(self.s.db.total_changes,changes)
        self.assertEqual(len([i for i in self.state()["incidents"] if i["kind"]=="offline"]),1)

    def test_report_does_not_move_to_reused_id(self):
        b=self.ready()
        loan={"loan_id":self.student("take",b).json()["loan_id"]}
        self.student("problem",loan|{"text":"Повреждён экран"})
        self.student("return",loan)
        self.assertEqual(self.post("devices/QA-01/remove").status_code,200)
        new=self.ready()
        self.assertFalse(self.state()["reports"])
        self.assertEqual(self.student("take",new).status_code,200)
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM pupil_reports").fetchone()[0],1)

    def test_detach_keeps_issue_open(self):
        b=self.ready()
        loan={"loan_id":self.student("take",b).json()["loan_id"]}
        self.student("problem",loan|{"text":"Зарядка"})
        self.student("return",loan)
        self.assertEqual(self.post("devices/QA-01/detach").status_code,200)
        self.assertEqual(len(self.state()["reports"]),1)
        self.assertEqual(self.student("take",b).status_code,409)

    def test_multiple_reports_must_all_be_closed(self):
        b=self.ready()
        loan={"loan_id":self.student("take",b).json()["loan_id"]}
        for t in ["Клавиатура","Экран"]:
            self.assertEqual(self.student("problem",loan|{"text":t}).status_code,200)
        self.student("return",loan)
        reports=self.state()["reports"]
        for r in reports:
            self.assertEqual(self.student("take",b).status_code,409)
            self.post("reports/%s/resolve"%r["id"])
        self.assertEqual(self.student("take",b).status_code,200)

    def test_return_without_telemetry(self):
        loan=self.student("take",self.ready()).json()["loan_id"]
        with self.s.tx() as c:c.execute("UPDATE devices SET last_seen=1")
        self.assertEqual(self.student("return",{"loan_id":loan}).status_code,200)
        self.assertEqual(self.state()["counts"]["ready"],0)

    def test_race_different_students(self):
        b=self.ready()
        people=[fixture.auth(self.post("accounts",{"role":"student","username":f"R-{i}"}).json()["key"]) for i in range(42)]
        with ThreadPoolExecutor(12) as pool:
            codes=list(pool.map(lambda h:self.student("take",b,h).status_code,people))
        self.assertEqual(codes.count(200),1)
        self.assertEqual(codes.count(409),41)
        self.assertEqual(self.state()["loans"][0]["borrower"],"R-"+str(codes.index(200)))

    def test_paused_blocks_checkout(self):
        b=self.ready()
        self.assertEqual(self.post("devices/QA-01/pause",{"paused":True}).status_code,200)
        self.assertEqual(self.student("take",b).status_code,409)

    def test_installing_blocks_claim_until_report(self):
        b=self.ready()
        p=self.post("assistant",{"text":"Обнови Python на QA-01"}).json()["plan"]
        self.post("software/"+p["id"]+"/confirm")
        item=self.post("agent/QA-01/apps",{},self.agent).json()["items"][0]
        self.assertEqual(item["code"],"upgrade-python")
        for status in ["start","finished"]:
            self.assertEqual(self.post("agent/QA-01/apps-result",dict(id=item["id"],status=status),self.agent).status_code,200)
            self.assertEqual(self.student("take",b).status_code,409 if status=="start" else 200)
