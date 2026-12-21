"""Optional browser integration smoke test; requires local Playwright + Chromium."""
import json, os, secrets, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
def main():
    admin=secrets.token_urlsafe(36)
    with tempfile.TemporaryDirectory(prefix="labwatch-ui-") as tmp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0)); port=sock.getsockname()[1]
        origin=f"http://127.0.0.1:{port}"
        env=os.environ.copy();env.update(LABWATCH_DATA_DIR=tmp,LABWATCH_ADMIN_KEY=admin,PORT=str(port));env.pop("SANDBASE_API_KEY",None)
        proc=subprocess.Popen([sys.executable,str(ROOT/"railway_entry.py")],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        def request(path,key=None,body=None):
            data=None if body is None else json.dumps(body).encode()
            headers={"Content-Type":"application/json"}
            if key:headers["Authorization"]="Bearer "+key
            with urllib.request.urlopen(urllib.request.Request(origin+path,data=data,headers=headers),timeout=4) as r:return json.load(r)
        try:
            for _ in range(60):
                try:
                    if request("/health")["ok"]:break
                except (OSError,ValueError):time.sleep(.15)
            else:raise RuntimeError("local server not ready")
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_BIN") or None,headless=True)
                p=browser.new_page(viewport={"width":1280,"height":800})
                errors=[];p.on("pageerror",lambda e: errors.append(str(e)))
                p.on("dialog",lambda dialog:dialog.accept())
                p.goto(origin)
                p.locator("#key").fill("wrong")
                p.locator("#login-form button").click()
                expect(p.locator("#login-error")).to_contain_text("Войдите",timeout=6000)
                p.locator("#key").fill(admin);p.locator("#login-form button").click()
                expect(p.locator("#shell")).to_be_visible(timeout=6000)
                def navigate(title):p.get_by_role("button",name=title,exact=True).click()
                def register(device):
                    navigate("Устройства")
                    p.locator("#register-form [name=id]").fill(device)
                    p.locator("#register-form [name=label]").fill("Test "+device)
                    p.locator("#register-form [name=room]").fill("QA")
                    # Wait across a polling refresh while a form input is focused.
                    p.wait_for_timeout(3200)
                    assert p.locator("#register-form [name=id]").input_value()==device
                    assert p.locator("#register-form button").get_attribute("type")=="button"
                    with p.expect_response(lambda r:r.url.endswith("/api/devices") and r.request.method=="POST") as created:
                        p.locator("#register-form button").click()
                    assert created.value.status==200
                    assert p.url.rstrip("/")==origin
                    expect(p.locator("#shell")).to_be_visible()
                    expect(p.locator("#token-code")).to_be_visible(timeout=6000)
                    token=p.locator("#token-code").inner_text()
                    p.locator("dialog button[data-action=close]").click()
                    expect(p.locator("#token-code")).to_have_count(0)
                    p.wait_for_timeout(200)
                    return token
                agent=register("qa-01")
                print("PASS login rejection + authorized login + lowercase device ID / token display",flush=True)
                def sample(**kwargs):
                    return {"sample_id":uuid.uuid4().hex,"measured_at":time.time(),"cpu":20,"ram":40,"disk":30,"battery":80,"charging":False,"cache_ok":True,"remediation_enabled":True}|kwargs
                request("/api/agent/QA-01/telemetry",agent,sample())
                navigate("Выдача")
                p.locator("#checkout-form [name=device]").fill("labwatch: qa-01")
                p.locator("#checkout-form [name=borrower]").fill("U-01")
                p.locator("#checkout-form button").click()
                expect(p.get_by_text("Выдача зарегистрирована")).to_be_visible(timeout=6000)
                expect(p.locator("button[data-action=quick-return][data-id=QA-01]")).to_be_visible(timeout=6000)
                p.locator("button[data-action=quick-return][data-id=QA-01]").click()
                expect(p.get_by_text("Возврат зарегистрирован")).to_be_visible(timeout=6000)
                expect(p.locator("button[data-action=quick-return][data-id=QA-01]")).to_have_count(0,timeout=6000)
                print("PASS QR-text checkout, active loan, quick return and history",flush=True)
                agent2=register("QA-02")
                navigate("Выдача")
                p.locator("#checkout-form [name=device]").fill("QA-02");p.locator("#checkout-form [name=borrower]").fill("U-02")
                p.locator("#checkout-form button").click()
                expect(p.locator("#error")).to_contain_text("телеметрию",timeout=6000)
                p.locator("#checkout-form [name=manual_confirmed]").check()
                p.locator("#checkout-form button").click()
                expect(p.locator("button[data-action=quick-return][data-id=QA-02]")).to_be_visible(timeout=6000)
                p.locator("#return-form [name=device]").fill("LABWATCH:QA-02");p.locator("#return-form button").click()
                expect(p.locator("button[data-action=quick-return][data-id=QA-02]")).to_have_count(0,timeout=6000)
                print("PASS failed unverified checkout, explicit manual checkout and offline return",flush=True)
                request("/api/agent/QA-01/telemetry",agent,sample(ram=97,battery=15))
                p.wait_for_timeout(3300)
                navigate("Инциденты")
                expect(p.get_by_text("Высокая загрузка памяти",exact=True)).to_be_visible(timeout=6000)
                expect(p.get_by_text("Низкий заряд",exact=True)).to_be_visible(timeout=6000)
                p.get_by_role("row").filter(has_text="Высокая загрузка памяти").get_by_role("button",name="Открыть").click()
                p.get_by_role("button",name="Объяснить",exact=True).click()
                expect(p.locator("#dialog-content")).to_contain_text("Что проверить",timeout=6000)
                p.locator("dialog button[data-action=close]").click()
                print("PASS RAM/battery incidents and rule-based diagnosis",flush=True)
                p.set_viewport_size({"width":390,"height":844})
                expect(p.locator("#logout")).to_be_visible()
                p.locator("#logout").click();expect(p.locator("#login")).to_be_visible()
                assert not errors,errors
                browser.close()
            # Actual agent process with only temporary directory, localhost HTTP and no installation.
            aenv=env.copy();aenv["LOCALAPPDATA"]=tmp
            cmd=[sys.executable,str(ROOT/"agent.py"),"--server",origin,"--device","QA-02","--once"]
            result=subprocess.run(cmd,input=agent2+"\n",text=True,env=aenv,capture_output=True,timeout=20)
            assert result.returncode==0,result.stderr
            assert "Sample accepted: True" in result.stdout
            print("PASS actual agent sends one real sample; no service installation",flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
    assert not Path(tmp).exists()
    print("PASS isolated browser, agent, server, and temporary files cleaned",flush=True)
if __name__=="__main__":main()
