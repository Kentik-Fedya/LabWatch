"""One-device, localhost-only smoke test. No services, secrets, or cloud requests."""
import http.server
import json
import secrets
import tempfile
import threading
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
try:
    from agent import collect, rebuild_cache, cache_ok, approved_action, make_client, ACTION
except ImportError:
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    from agent import collect, rebuild_cache, cache_ok, approved_action, make_client, ACTION

def run():
    token=secrets.token_urlsafe(32)
    calls=[]
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            if self.path!="/api/agent/SELFTEST/telemetry" or self.headers.get("Authorization")!="Bearer "+token:
                self.send_error(403);return
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<16384:self.send_error(400);return
            sample=json.loads(self.rfile.read(size))
            if not all(0<=sample[k]<=100 for k in ("cpu","ram","disk")):self.send_error(400);return
            calls.append(sample)
            self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"duplicate":false,"job":null}')
    with tempfile.TemporaryDirectory(prefix="labwatch-selftest-") as d:
        root=Path(d)
        marker=root/"unchanged.txt";marker.write_text("test")
        assert rebuild_cache(root) and cache_ok(root)
        data=collect(root,False)
        assert not data["remediation_enabled"]
        with http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                send=make_client("http://127.0.0.1:"+str(server.server_port),"SELFTEST",token,None)
                assert send("telemetry",data)=={"duplicate":False,"job":None}
                assert len(calls)==1
            finally:
                server.shutdown();thread.join(timeout=3)
        (root/"agent-cache.json").write_text("test corruption")
        assert not cache_ok(root)
        assert not approved_action(root,"unapproved",True)[0]
        assert not approved_action(root,ACTION,False)[0]
        assert approved_action(root,ACTION,True)[0]
        assert marker.read_text()=="test"
        assert cache_ok(root)
        print("PASS: metrics, localhost telemetry, authorization, read-only default, own-cache recovery")
    assert not root.exists()
    print("PASS: temporary test directory removed. No task, credentials or application installed.")

if __name__=="__main__":
    try: run()
    except Exception as exc:
        print("FAIL:",type(exc).__name__);sys.exit(1)
