"""Loopback-only test with actual HTTP, FastAPI, SQLite and the frontend JS in Node.
The DOM is a test double. No production service, API key, browser or device needed.
"""
import os,json,secrets,socket,sys,tempfile,threading,subprocess,time
from pathlib import Path
import uvicorn
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from railway_entry import build
from labwatch.lending import sticker

def run():
    with tempfile.TemporaryDirectory() as tmp,socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
        admin=secrets.token_urlsafe(36)
        app=build(dict(LABWATCH_ADMIN_KEY=admin,LABWATCH_DATA_DIR=tmp))
        server=uvicorn.Server(uvicorn.Config(app,log_level="error",access_log=False))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            assert server.started
            db=app.state.store
            device=db.register('QA-08','QA-08','A','test')
            local=db.register('PY-01','PY-01','A','test')
            pyagent=subprocess.run([sys.executable,'agent.py','--server',f'http://127.0.0.1:{port}','--device','PY-01','--once'],
                cwd=ROOT,env={**os.environ,"LOCALAPPDATA":tmp},input=local+"\n",text=True,timeout=20,capture_output=True)
            assert pyagent.returncode==0 and "Sample accepted: True" in pyagent.stdout,"Legacy agent failed"
            pc=next(d for d in db.snapshot()["devices"] if d["id"]=="PY-01")
            assert pc["fresh"] and 0<=pc["ram_available"]<=pc["ram_total"] and 0<=pc["disk_free"]<=pc["disk_total"]
            print("PASS one real Python agent sample over localhost (no Windows service)")
            config=dict(origin=f'http://127.0.0.1:{port}',admin=admin,device=device,code=sticker(db,'QA-08'))
            subprocess.run(['node','tests/integration_http.js'],input=json.dumps(config),cwd=ROOT,text=True,timeout=30,check=True)
        finally:
            server.should_exit=True
            thread.join(6)
            assert not thread.is_alive()

if __name__=='__main__':run()
