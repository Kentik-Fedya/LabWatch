import unittest
import test_access086 as fixtures
from unittest.mock import patch
from labwatch import catalog

class Tab(unittest.TestCase):
    setUp=fixtures.Accounts.setUp
    post=fixtures.Accounts.post
    create=fixtures.Accounts.create
    def tab(self,headers):
        result=self.post("tab",{},headers)
        self.assertEqual(result.status_code,200,result.text)
        cookie=result.headers["set-cookie"]
        for v in ("__Host-lw-","HttpOnly","Secure","SameSite=strict"):self.assertIn(v,cookie)
        self.assertEqual(set(result.json()),{"tab"})
        return {"Authorization":"Tab "+result.json()["tab"]}
    def state(self,h):return self.client.get("/api/state",headers=h)
    def test_tab_and_logout(self):
        h=self.tab(self.root)
        self.assertEqual(self.state(h).json()["staff"]["role"],"curator")
        self.assertEqual(self.state(h|{"sec-fetch-site":"cross-site"}).status_code,401)
        self.assertEqual(self.state({}).status_code,401)
        self.assertEqual(self.post("tab",{},h).status_code,403)
        self.assertEqual(self.post("logout",{},h).status_code,200)
        self.assertEqual(self.state(h).status_code,401)
    def test_isolated_and_stale(self):
        _,creds=self.create("child","student")
        curator=self.tab(self.root)
        student=self.tab(creds)
        self.assertEqual(self.state(student).json()["staff"]["role"],"student")
        self.assertEqual(self.state(creds).status_code,401)
        self.assertEqual(self.post("assistant",{"text":"Найди Discord"},student).status_code,403)
        self.assertEqual(self.post("materials",{"folder":"Папка","target":"все ПК","files":[]},student).status_code,403)
        self.assertEqual(self.state(curator).json()["staff"]["role"],"curator")
        self.post("accounts/child/revoke",{},curator)
        self.assertEqual(self.state(student).status_code,401)
        with self.db.tx() as c:c.execute("UPDATE web_sessions SET touched=touched-901")
        self.assertEqual(self.state(curator).status_code,401)
    def test_lookup(self):
        h=self.tab(self.root)
        with patch("labwatch.ai.http.client.HTTPSConnection") as provider:
            for q,answer in (("Найди дискорд","Discord.Discord"),("Найди программу VS Code","LabWatch"),("Найди QQQ_no_exist","нет совпадений")):
                r=self.post("assistant",dict(text=q,external=True),h).json()
                self.assertIn(answer,r["text"])
                self.assertFalse(r["ai"])
                self.assertNotIn("plan",r)
            provider.assert_not_called()
        self.assertEqual(self.db.db.execute("SELECT COUNT(*) FROM workplans").fetchone()[0],0)
        self.assertEqual(catalog.find("дискорд")[0],"Discord.Discord")
        self.assertIsNone(catalog.find("firef")[0])
