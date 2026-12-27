import unittest
from unittest.mock import patch
import test_materials as shared

class Editions(unittest.TestCase):
    post=shared.Materials.post
    register=shared.Materials.register
    def setUp(self):
        shared.Materials.setUp(self)
        self.register("PC-02","0.9.2")
    def command(self,text):
        return self.post("assistant",dict(text=text,external=True),self.cur).json()["plan"]
    def control(self,pc="PC-02"):
        return self.post("agent/"+pc+"/control",{},self.agents[pc]).json().get("edition")
    def report(self,item,state,pc="PC-02"):
        return self.post("agent/"+pc+"/apps-result",dict(item,status=state),self.agents[pc]).status_code
    def confirm(self,plan,who=None):
        return self.post("software/"+plan["id"]+"/confirm",{},who or self.cur).status_code

    def test_one_click(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as net:
            plan=self.command("Луч, установи приложение VS Code на все ПК")
            self.assertTrue(plan["automatic"])
            self.assertEqual(plan["excluded"],["PC-01"])
            self.assertEqual(plan["targets"],["PC-02"])
            self.assertIsNone(self.control())
            self.assertEqual(self.confirm(plan,self.student),403)
            self.assertEqual(self.confirm(plan,self.admin),409)
            self.assertEqual(self.confirm(plan),200)
            self.assertEqual(self.confirm(plan),409)
            self.assertIsNone(self.control("PC-01"))
            self.assertFalse(self.post("agent/PC-02/apps",{},self.agents["PC-02"]).json()["items"])
            item=self.control()
            self.assertEqual(set(item),{"id","code"})
            self.assertTrue(item["code"].startswith("zip:vscode-"))
            self.assertEqual(self.report(item,"start","PC-01"),404)
            self.assertEqual(self.report(item,"finished"),409)
            self.assertEqual(self.report(dict(item,code="zip:fake"),"start"),409)
            self.assertEqual(self.report(item,"start"),200)
            self.assertEqual(self.report(item,"start"),409)
            self.assertIsNone(self.control())
            self.assertEqual(self.report(item,"publish"),200)
            self.assertEqual(self.report(item,"finished"),200)
            self.assertEqual(self.report(item,"finished"),200)
            job=self.http.get("/api/software",headers=self.cur).json()["jobs"][0]
            self.assertEqual(job["state"],"installed")
            self.assertIn("Code.exe",job["location"])
            path="/api/software/"+plan["id"]+"/progress"
            self.assertEqual(self.http.get(path,headers=self.cur).json()["counts"],{"installed":1})
            self.assertEqual(self.http.get(path,headers=self.student).status_code,403)
            self.assertFalse(self.http.get(path,headers=self.admin).json()["counts"])
            net.assert_not_called()

    def test_catalog(self):
        for title in ("Блендер","Notepad++","SumatraPDF","GeoGebra","Arduino IDE","SQLite Browser","Go","Godot"):
            plan=self.command("Поставь "+title+" на ПК PC-02")
            self.assertTrue(plan["automatic"],title)
            self.assertEqual(self.confirm(plan),200)
            item=self.control()
            self.assertEqual(self.report(item,"start"),200)
            self.assertEqual(self.report(item,"network"),200)
        self.assertFalse(self.command("Установи Mozilla.Firefox на PC-02")["automatic"])
        self.assertTrue(self.command("Установи VS Code на PC-01")["needs_update"])
        self.assertIsNone(self.control())

    def test_bound_and_cancelled(self):
        for n in range(3,7): self.register(f"PC-0{n}","0.9.2")
        plan=self.command("Установи GeoGebra на все ПК")
        self.assertEqual(self.confirm(plan),200)
        self.register("PC-07","0.9.2")
        self.assertIsNone(self.control("PC-07"))
        for pc in plan["targets"][:4]:
            item=self.control(pc)
            self.assertEqual(self.report(item,"start",pc),200)
        self.assertIsNone(self.control("PC-06"))
        self.assertEqual(self.report(item,"integrity",pc),200)
        last=self.control("PC-06")
        self.assertEqual(self.post("software/"+last["id"]+"/decision",{"decision":"verified"}).status_code,409)
        self.assertEqual(self.post("software/"+last["id"]+"/decision",{"decision":"cancelled"}).status_code,200)
        self.assertEqual(self.report(last,"start","PC-06"),409)


    def test_revoke_before_publish(self):
        plan=self.command("Установи Godot на PC-02")
        self.assertEqual(self.confirm(plan),200)
        item=self.control()
        self.assertEqual(self.report(item,"start"),200)
        self.assertEqual(self.post("accounts/alice/revoke").status_code,200)
        self.assertEqual(self.report(item,"publish"),409)
