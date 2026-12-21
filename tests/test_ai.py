"""Network-free tests for the three external API protocols and local key storage."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from labwatch.ai import AIConfig, Advisor, PRESETS, build_request, load_config, save_config, configure
KEY="fake-secret-that-must-not-leak"
def cfg(protocol="chat",base="https://service.example.test/v1",token_field="max_tokens"):
    return AIConfig("Test provider",base,"test/model",KEY,protocol,token_field)
def response(conn,status=200,body=None):
    r=conn.return_value.getresponse.return_value
    r.status=status
    r.read.return_value=json.dumps(body if body is not None else {}).encode()
    return r
def ask(a):
    return a.explain("cache","Cache self-check failed",{"cpu":14,"ram":40,"battery":80,"cache_ok":False,"borrower":"U-999","device_id":"TEST-01"})
class ExternalAI(unittest.TestCase):
    def test_preset_urls(self):
        for name,base,protocol,field,model in PRESETS[:-1]:
            c=AIConfig(name,base,model or "test",KEY,protocol,field)
            self.assertTrue(c.endpoint.startswith("https://"))
            self.assertTrue(c.endpoint.endswith(("/chat/completions","/messages")))
            self.assertNotIn(KEY,repr(c))
    def test_full_endpoint_and_trailing_slash(self):
        self.assertEqual(cfg(base="https://api.example.test/v1/chat/completions/").endpoint,"https://api.example.test/v1/chat/completions")
    def test_invalid_urls(self):
        for url in ("http://example.test/v1","https://user:pass@example.test","https://example.test/v1?key=x","https://example.test/v1#x","https://example.test:0","https://example.test:abc","https://example.test/../v1"):
            with self.subTest(url=url),self.assertRaises(ValueError):cfg(base=url)
    def test_invalid_model_and_key(self):
        with self.assertRaises(ValueError):AIConfig("p","https://api.example.test","test model",KEY)
        with self.assertRaises(ValueError):AIConfig("p","https://api.example.test","m","abc\r\nx")
        with self.assertRaises(ValueError):AIConfig("p","https://api.example.test/"+KEY,"m",KEY)
    def test_config_persistent_and_private(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ai_config.json"
            self.assertIsNone(load_config(p))
            save_config(p,cfg())
            self.assertEqual(load_config(p),cfg())
            if os.name!="nt":self.assertEqual(p.stat().st_mode & 0o777,0o600)
            p.write_text("{}")
            with self.assertRaises(ValueError):load_config(p)
    def test_config_cli_session_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ai_config.json"
            with patch("builtins.input",side_effect=["1","","n"]),patch("labwatch.ai.getpass.getpass",return_value=KEY):
                c=configure(p)
            self.assertEqual(c.model,"openrouter/free")
            self.assertFalse(p.exists())
    def test_config_cli_persist(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ai_config.json"
            with patch("builtins.input",side_effect=["2","my-model","yes"]),patch("labwatch.ai.getpass.getpass",return_value=KEY):
                c=configure(p)
            self.assertEqual(load_config(p),c)
    def test_chat_protocol(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            response(conn,body={"choices":[{"message":{"content":"ОК"}}]})
            r=ask(Advisor(cfg(token_field="max_completion_tokens")))
            self.assertTrue(r["ai"])
            method,path,body,headers=conn.return_value.request.call_args.args
            p=json.loads(body)
            self.assertEqual((method,path),("POST","/v1/chat/completions"))
            self.assertEqual(headers["Authorization"],"Bearer "+KEY)
            self.assertEqual(p["max_completion_tokens"],1024)
            self.assertNotIn("U-999",str(p));self.assertNotIn("TEST-01",str(p))
            self.assertNotIn("tools",p);self.assertNotIn(KEY,str(p))
    def test_anthropic_protocol(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            response(conn,body={"content":[{"type":"thinking","thinking":"private"},{"type":"text","text":"ОК"}]})
            r=ask(Advisor(cfg("anthropic")))
            self.assertTrue(r["ai"]);self.assertEqual(r["text"],"ОК")
            _,path,body,h=conn.return_value.request.call_args.args
            self.assertEqual(path,"/v1/messages")
            self.assertEqual(h["x-api-key"],KEY)
            self.assertEqual(h["anthropic-version"],"2023-06-01")
            self.assertNotIn("Authorization",h)
            self.assertEqual(json.loads(body)["max_tokens"],1024)
    def test_responses_protocol(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            response(conn,body={"output":[{"type":"message","content":[{"type":"output_text","text":"ОК"}]}]})
            r=ask(Advisor(cfg("responses")))
            self.assertTrue(r["ai"]);self.assertEqual(r["text"],"ОК")
            _,path,body,h=conn.return_value.request.call_args.args
            self.assertEqual(path,"/v1/responses")
            self.assertFalse(json.loads(body)["store"])
            self.assertEqual(json.loads(body)["max_output_tokens"],1024)
    def test_http_errors_and_no_redirects(self):
        for status in (301,302,400,401,402,403,429,500):
            with self.subTest(status=status),patch("labwatch.ai.http.client.HTTPSConnection") as conn:
                response(conn,status,{"error":KEY})
                r=ask(Advisor(cfg()))
                self.assertFalse(r["ai"]);self.assertNotIn(KEY,str(r))
                self.assertEqual(conn.call_count,1)
                self.assertEqual(conn.return_value.request.call_count,1)
    def test_malformed_and_oversize(self):
        for body in (b"{}",b"not-json",b"x"*300000,b'{"choices":[]}'):
            with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
                r=response(conn);r.read.return_value=body
                self.assertFalse(ask(Advisor(cfg()))["ai"])
    def test_no_second_call_during_cooldown(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            response(conn,body={"choices":[{"message":{"content":"OK"}}]})
            a=Advisor(cfg())
            self.assertTrue(ask(a)["ai"])
            self.assertFalse(ask(a)["ai"])
            self.assertEqual(conn.call_count,1)
    def test_key_echo_redacted(self):
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            response(conn,body={"choices":[{"message":{"content":KEY}}]})
            self.assertNotIn(KEY,str(ask(Advisor(cfg()))))
    def test_daily_limit(self):
        a=Advisor(cfg())
        import time
        a.request_day=time.strftime("%Y-%m-%d")
        a.request_count=30
        with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
            self.assertFalse(ask(a)["ai"]);conn.assert_not_called()
    def test_busy_no_call(self):
        a=Advisor(cfg());a.lock.acquire()
        try:
            with patch("labwatch.ai.http.client.HTTPSConnection") as conn:
                self.assertFalse(ask(a)["ai"]);conn.assert_not_called()
        finally:a.lock.release()
if __name__=="__main__":unittest.main()
