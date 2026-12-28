"""Optional browser integration smoke test; requires local Playwright + Chromium."""
import json, os, re, secrets, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid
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
        for k in ("LABWATCH_RETIRE_BEFORE_UTC","LABWATCH_AI_PROBE","RAILWAY_PROJECT_ID","RAILWAY_VOLUME_MOUNT_PATH"):
            env.pop(k,None)
        native=(ROOT/"LabWatch.exe").is_file()
        # A local instance, isolated database and a synthetic administrator. Never enroll on the live service.
        start="import labwatch.panel as panel;panel.ORIGIN='http://127.0.0.1';import railway_entry;railway_entry.main()"
        proc=subprocess.Popen([sys.executable,"-B","-c",start],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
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
                p.set_default_timeout(7000)
                errors=[];p.on("pageerror",lambda e: errors.append(str(e)))
                p.on("dialog",lambda dialog:dialog.accept())
                p.goto(origin)
                expect(p.locator("#shell footer")).to_have_count(0)
                expect(p.locator("#login .brand-symbol circle")).to_have_count(0)
                def plus(selector,pseudo=None):
                    assert p.locator(selector).evaluate("""(el,pseudo)=>{
                        const css=getComputedStyle(el,pseudo);
                        return css.backgroundSize==='14px 2px, 2px 14px' &&
                            css.clipPath==='none' && (el.tagName!=='SELECT'||css.appearance==='none')
                    }""",pseudo),selector
                def ray(selector):
                    el=p.locator(selector+" .ray-art")
                    expect(el).to_be_visible()
                    assert el.evaluate("async el=>{await el.decode();return el.naturalWidth===344}")
                plus("#login summary","::before")
                p.locator("#login summary").click()
                expect(p.locator("#login details p")).to_contain_text("Ключи только для кураторов")
                p.locator("#login summary").click()
                p.locator("#key").fill("wrong")
                p.locator("#login-form button").click()
                expect(p.locator("#login-error")).to_contain_text("Войдите",timeout=6000)
                p.locator("#key").fill(admin);p.locator("#login-form button").click()
                expect(p.locator("#shell")).to_be_visible(timeout=6000)
                expect(p.locator("#nav [data-page=software]")).to_have_count(0)
                p.reload()
                expect(p.locator("#shell")).to_be_visible()
                assert admin not in p.evaluate("JSON.stringify(sessionStorage)") and "lw-" not in p.evaluate("document.cookie")
                print("PASS key login refresh without storing key",flush=True)
                plus("#add-device .plus-icon")
                ray("#orb")
                p.locator("#orb").click()
                ray(".mini-welcome")
                expect(p.locator("#mini-device")).not_to_be_visible()
                def check_spacing(page):
                    # Compare real boxes, including separate rows after wrapping.
                    problems=page.evaluate("""()=>{
                        const groups=['#nav','.side-bottom','.chips','.actions','#members .account-row>div',
                            '.swatches','#quick-theme','.stats','#chat-tools','.prompts','.answer-tools',
                            '.hero-buttons','#mini header','.setup-links'];
                        const failures=[];
                        for(const group of document.querySelectorAll(groups.join(','))){
                            const buttons=[...group.querySelectorAll(':scope > :is(button,a,select)')]
                                .map(el=>el.getBoundingClientRect()).filter(r=>r.width && r.height);
                            buttons.forEach((a,i)=>{
                                for(const b of buttons.slice(i+1)){
                                    const gap=Math.max(b.left-a.right,a.left-b.right,b.top-a.bottom,a.top-b.bottom);
                                    if(gap<7.5) failures.push([group.id||group.className,i,gap]);
                                }
                            });
                        }
                        return failures;
                    }""")
                    assert not problems,(page.viewport_size,problems)

                def check_selection(selected,neighbor):
                    p.locator(neighbor).first.hover()
                    # Wait for the background transition before comparing the two states.
                    p.wait_for_function("""([active,other])=>{
                        const a=document.querySelector(active), b=document.querySelector(other);
                        if(!a || !b || a.getAnimations().length || b.getAnimations().length) return false;
                        const style=getComputedStyle(a);
                        return style.backgroundColor!==getComputedStyle(b).backgroundColor;
                    }""",arg=[selected,neighbor])
                    assert p.locator(selected).evaluate(r"""el=>{
                        const luminance=color=>{
                            const [r,g,b]=color.match(/[0-9.]+/g).slice(0,3).map(n=>n/255)
                                .map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
                            return r*.2126+g*.7152+b*.0722;
                        };
                        const s=getComputedStyle(el), a=luminance(s.color), b=luminance(s.backgroundColor);
                        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5;
                    }"""),selected

                def centered(selector):
                    assert p.locator(selector).evaluate("""el=>{
                        const a=el.getBoundingClientRect(),b=el.querySelector('svg').getBoundingClientRect();
                        return Math.abs(a.x+a.width/2-b.x-b.width/2)<1 && Math.abs(a.y+a.height/2-b.y-b.height/2)<1
                    }"""),selector
                def check_mini():
                    assert p.locator("#mini").evaluate("""async el=>{
                        await Promise.all(el.getAnimations().map(a=>a.finished));
                        const rect=el.getBoundingClientRect(),bottom=innerHeight-rect.bottom;
                        return bottom>=0 && bottom<=20 && rect.top>=0 && rect.height<460
                    }""")
                check_mini()
                check_spacing(p)
                p.set_viewport_size({"width":350,"height":700})
                check_mini()
                check_spacing(p)
                for selector in ("html", ".sidebar", "#nav", "#mini-log"):
                    expect(p.locator(selector)).to_have_css("scrollbar-width","none")
                assert p.locator("#nav").evaluate("""nav=>{
                    const start=nav.scrollLeft;
                    nav.scrollLeft=40;
                    const moved=nav.scrollLeft>0 && getComputedStyle(nav).overflowX==="auto";
                    nav.scrollLeft=start;
                    return moved
                }""")
                print("PASS hidden scrollbars and scrollable mobile menu",flush=True)
                p.set_viewport_size({"width":1280,"height":800})
                centered("#mini-form button.primary")
                p.locator("#mini-text").fill("Черновик")
                p.locator("#expand-mini").click()
                expect(p.locator("#ask-text")).to_have_value("Черновик")
                plus("#chat-tools .plus-icon")
                ray(".chat-welcome")
                p.emulate_media(reduced_motion="reduce")
                expect(p.locator(".chat-welcome .ray-art")).to_have_css("animation-name","none")
                p.emulate_media(reduced_motion="no-preference")
                expect(p.locator(".chat-welcome .ray-art")).to_have_css("animation-name","ray-float")
                print("PASS W mark, symmetric plus icons, Ray images and reduced motion",flush=True)
                expect(p.locator("#orb")).not_to_be_visible()
                expect(p.locator("#assistant-device")).to_have_count(0)
                p.locator("#ask-text").fill("")
                print("PASS mini chat draft and no empty PC picker",flush=True)
                expect(p.locator("#nav [data-page=profile]")).to_have_count(0)
                def navigate(title):
                    if title=="Профиль":
                        p.locator("#subtitle").click()
                        expect(p.locator("#subtitle")).to_have_attribute("aria-current","page")
                    else:
                        p.locator("#nav").get_by_role("button",name=title,exact=True).click()
                def register(device):
                    navigate("Устройства")
                    p.locator("#register-form [name=device_code]").fill(device)
                    p.locator("#register-form [name=label]").fill("Test "+device)
                    p.locator("#register-form [name=room]").fill("QA")
                    # Wait across a polling refresh while a form input is focused.
                    p.wait_for_timeout(3200)
                    assert p.locator("#register-form [name=device_code]").input_value()==device
                    assert p.locator("#register-form button").get_attribute("type")=="button"
                    with p.expect_response(lambda r:r.url.endswith("/api/devices") and r.request.method=="POST") as created:
                        p.locator("#register-form button").click()
                    assert created.value.status==200
                    assert p.url.rstrip("/")==origin
                    expect(p.locator("#shell")).to_be_visible()
                    if native:
                        expect(p.locator("#install-command,#check-command")).to_have_count(0)
                        expect(p.locator("#pair-status")).to_contain_text("Код действует ещё",timeout=6000)
                        with p.expect_download() as downloaded:
                            p.locator("dialog [data-action=installer]").click()
                        attachment=downloaded.value
                        assert attachment.suggested_filename=="LabWatch-0.9.3.exe"
                        blob=attachment.path().read_bytes()
                        attachment.delete()
                        binary=(ROOT/"LabWatch.exe").read_bytes()
                        assert len(binary)>500000 and binary.startswith(b"MZ") and admin.encode() not in blob
                        marker=b"\nLABWATCH-PAIR-V1:"
                        assert blob.startswith(binary+marker)
                        code=blob[len(binary+marker):].decode()
                        reply=request("/api/enroll",body={"code":code})
                        assert reply["device"]==device.upper()
                        token=reply["token"]
                        assert token.encode() not in blob
                        try:
                            request("/api/enroll",body={"code":code})
                        except urllib.error.HTTPError as ex:assert ex.code==410
                        else:raise AssertionError("Pairing code replayed")
                        print("PASS one-use installer",len(blob),"bytes",flush=True)
                    else:
                        expect(p.locator("#token-code")).to_be_visible(timeout=6000)
                        token=p.locator("#token-code").inner_text()
                    p.locator("dialog button[data-action=close]").click()
                    expect(p.locator("#token-code")).to_have_count(0)
                    p.wait_for_timeout(200)
                    return token
                agent=register("qa-01")
                print("PASS login rejection + authorized login + lowercase device ID and registration",flush=True)
                def sample(**kwargs):
                    return {"sample_id":uuid.uuid4().hex,"measured_at":time.time(),"agent_version":"0.9.3","ram_total":8<<30,"ram_available":3<<30,"disk_total":256<<30,"disk_free":96<<30,"cpu":20,"ram":40,"disk":30,"battery":80,"charging":False,"cache_ok":True,"remediation_enabled":True}|kwargs
                request("/api/agent/QA-01/telemetry",agent,sample())
                import sqlite3
                expect(p.locator("#nav [data-page=checkout]")).to_have_count(0)
                learner=request("/api/accounts",admin,{"role":"student","username":"SCAN01"})["key"]
                with urllib.request.urlopen(urllib.request.Request(origin+"/api/label/QA-01",headers={"Authorization":"Bearer "+admin})) as svg:
                    graphic=svg.read()
                    assert b"<svg" in graphic
                db=sqlite3.connect(Path(tmp)/"pilot.sqlite3")
                sticker=db.execute("select code from stickers where device_id='QA-01'").fetchone()[0]
                db.close()
                mobile=browser.new_page(viewport={"width":360,"height":780})
                mobile.on("pageerror",lambda e: errors.append(str(e)))
                mobile.goto(origin+"/#take="+sticker)
                if native:
                    mobile.add_script_tag(url=origin+"/static/jsQR.js")
                    import base64
                    assert mobile.evaluate("""async src=>{
                        const img=new Image();img.src=src;await img.decode();
                        const canvas=document.createElement('canvas');canvas.width=canvas.height=480;
                        const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,480,480);
                        ctx.drawImage(img,0,0,480,480);
                        return jsQR(ctx.getImageData(0,0,480,480).data,480,480)?.data
                    }""","data:image/svg+xml;base64,"+base64.b64encode(graphic).decode())==origin+"/#take="+sticker
                    print("PASS jsQR local decode",flush=True)
                mobile.locator("#key").fill(learner)
                mobile.locator("#login-form button").click()
                mobile.locator('[data-action="take"]').click()
                expect(mobile.locator(".learner")).to_contain_text("QA-01")
                check_spacing(mobile)
                assert mobile.evaluate("document.documentElement.scrollWidth<=innerWidth")
                navigate("Обзор")
                p.evaluate("() => refresh(true)")
                expect(p.locator("#view")).to_contain_text("SCAN01")
                mobile.locator('[data-action="problem"]').click()
                mobile.locator("#problem-form textarea").fill("Тачпад <b>зависает</b>")
                mobile.locator("#problem-form button").click()
                expect(mobile.locator("#dialog")).not_to_be_visible()
                mobile.wait_for_function("() => !busy")
                mobile.locator('[data-action="give-back"]').click()
                expect(mobile.locator(".learner")).to_contain_text("Взять ноутбук")
                mobile.close()
                p.evaluate("() => refresh(true)")
                expect(p.locator(".pupil-note")).to_contain_text("Тачпад <b>зависает</b>")
                p.locator('[data-action="resolved"]').click()
                expect(p.locator(".pupil-note")).to_have_count(0)
                p.locator('.stat[data-page=checkout]').click()
                expect(p.locator("#view")).to_contain_text("SCAN01")
                print("PASS mobile QR link, take, report, one-click return, curator history and resolution",flush=True)
                agent2=register("QA-02")
                request("/api/checkout",admin,{"device_id":"QA-02","borrower":"U-02","manual_confirmed":True})
                p.evaluate("() => refresh(true)")
                navigate("Обзор")
                p.locator('.stat[data-page=checkout]').click()
                p.locator("button[data-action=quick-return][data-id=QA-02]").click()
                expect(p.locator("button[data-action=quick-return][data-id=QA-02]")).to_have_count(0)
                print("PASS offline return by curator",flush=True)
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
                def idle():
                    p.wait_for_function("() => !busy")
                def close():
                    p.locator("dialog [data-action=close]").click()
                    expect(p.locator("dialog")).not_to_be_visible()
                idle()
                navigate("Агенты")
                p.locator("#agent-filter").focus()
                expect(p.locator("#agent-filter")).to_have_css("outline-style","none")
                p.locator("#agent-filter").fill("qa-01")
                expect(p.locator(".agent-row")).to_have_count(1)
                p.locator(".agent-row [data-action=diagnose]").click()
                expect(p.locator("dialog")).to_contain_text("Диагностика запрошена")
                code=request("/api/agent/QA-01/telemetry",agent,sample())["diagnostic_id"]
                request("/api/agent/QA-01/telemetry",agent,sample(diagnostic_id=code,system_events={"disk":2,"restarts":0,"crashes":None}))
                expect(p.locator("dialog")).to_contain_text("Получен ответ на запрос",timeout=7000)
                expect(p.locator("dialog")).to_contain_text("Ошибки диска")
                expect(p.locator("dialog")).to_contain_text("Доступно 3 из 8 ГиБ")
                expect(p.locator("dialog")).to_contain_text("Доступно 96 из 256 ГиБ")
                check_spacing(p)
                p.locator("dialog [data-action=pause]").click()
                expect(p.locator("dialog")).to_contain_text("Возобновить сбор")
                assert request("/api/agent/QA-01/control",agent,{})["paused"]
                expect(p.locator("dialog")).to_contain_text("Пауза подтверждена",timeout=7000)
                p.locator("dialog [data-action=resume]").click()
                expect(p.locator("dialog")).to_contain_text("Приостановить сбор")
                assert not request("/api/agent/QA-01/control",agent,{})["paused"]
                request("/api/agent/QA-01/telemetry",agent,sample())
                expect(p.locator("dialog [data-action=diagnose]")).to_be_visible(timeout=7000)
                print("PASS admin agent search, on-demand events, pause confirmation and resume",flush=True)
                assert p.locator(".agent-actions").last.evaluate("""el=>{
                    const b=[...el.children].map(x=>x.getBoundingClientRect());
                    return b.every(x=>Math.abs(x.height-b[0].height)<1)&&Math.abs(b[0].width-b[1].width)<1
                }""")
                p.locator("dialog [data-action=ask-device]").click()
                expect(p.locator("#assistant-device")).to_have_value("QA-01")
                plus("#assistant-device")
                p.locator("#assistant-form textarea").fill("Что с ноутбуком?")
                p.locator("#assistant-form button.primary").click()
                expect(p.locator("#answers")).to_contain_text("CPU 20%")
                expect(p.locator("[data-action=ai-settings]")).to_have_count(0)
                navigate("Настройки")
                p.locator("[data-action=ai-settings]").click()
                expect(p.locator("#model-form input[type=password]")).to_be_visible()
                idle();close()
                navigate("Помощник")
                expect(p.locator("#assistant-device")).to_have_value("QA-01")
                expect(p.locator("[data-action=share]")).to_have_count(0)
                p.locator("#ask-text").fill("Покажи ошибки QA-01")
                p.locator("#ask-text").press("Enter")
                expect(p.locator(".turn")).to_have_count(2)
                p.locator("[data-action=new-chat]").click()
                expect(p.locator(".turn")).to_have_count(0)
                p.locator("[data-action=dialogs]").click()
                idle()
                p.locator("dialog [data-action=open-chat]").click()
                expect(p.locator(".turn")).to_have_count(2)
                idle()
                p.locator("#ask-text").fill("Установи VS Code на QA-01")
                p.locator("#ask-text").press("Enter")
                expect(p.locator(".work-plan").filter(has_text="Visual Studio Code")).to_contain_text("Visual Studio Code")
                assert not request("/api/software",admin)["jobs"]
                expect(p.locator("[data-action=approve-app]")).to_contain_text("Установить на 1 ПК")
                p.locator("[data-action=approve-app]").click()
                expect(p.locator(".work-plan").filter(has_text="Visual Studio Code")).to_contain_text(re.compile("Одобрено|В очереди"))
                idle()
                p.locator("[data-action=plan-details]").click()
                expect(p.locator(".job-state")).to_contain_text("В очереди")
                p.locator("[data-action=cancel-app]").click()
                expect(p.locator(".job-state")).to_contain_text("Отменено")
                idle();close()
                idle()
                navigate("Помощник")
                p.locator("[data-action=dialogs]").click()
                idle()
                p.locator("dialog [data-action=delete-chat]").click()
                expect(p.locator("dialog")).to_contain_text("Сохранённых диалогов нет")
                idle();close()
                print("PASS local assistant, contextual chat, private history, install preview and cancellation",flush=True)
                request("/api/agent/QA-02/telemetry",agent2,sample())
                p.locator("#assistant-device").select_option("")
                p.locator("#ask-text").fill("Проверь все ПК")
                p.locator("#ask-text").press("Enter")
                expect(p.locator("[data-batch]")).to_contain_text("QA-02")
                check=request("/api/agent/QA-02/control",agent2,{})["diagnostic_id"]
                request("/api/agent/QA-02/telemetry",agent2,sample(diagnostic_id=check,system_events={"disk":2,"restarts":0,"crashes":None}))
                expect(p.locator("[data-batch]")).to_contain_text("Есть события Windows QA-02",timeout=7000)
                print("PASS grouped read-only check, live replies and partial Windows event counters",flush=True)
                idle()
                p.locator("#ask-text").fill("Создай папку Алгебра на QA-02")
                p.locator("#ask-text").press("Enter")
                expect(p.locator("#lesson-form [name=folder]")).to_have_value("Алгебра")
                expect(p.locator("#lesson-form select")).to_have_value("QA-02")
                p.locator("#lesson-form input[type=file]").set_input_files({"name":"lesson.txt","mimeType":"text/plain","buffer":b"lesson"})
                expect(p.locator(".file-list")).to_contain_text("lesson.txt")
                p.locator("#lesson-form [type=submit]").click()
                expect(p.locator("dialog")).to_contain_text("lesson.txt")
                assert not request("/api/materials",admin)["items"]
                check_spacing(p)
                p.locator("dialog [data-action=send-lesson]").click()
                expect(p.locator("#lesson-status")).to_contain_text("0 из 1")
                lesson=request("/api/agent/QA-02/control",agent2,{})["lesson"]
                request("/api/agent/QA-02/materials",agent2,{"lesson":lesson,"result":"saved"})
                expect(p.locator("#lesson-status")).to_contain_text("1 из 1",timeout=6500)
                close();idle()
                print("PASS lesson upload, explicit confirmation and delivery receipt",flush=True)
                # Exercise the actual browser controls without calling a paid service.
                def state_with_models(route):
                    response=route.fetch()
                    data=response.json()
                    data.update(ai_model="deepseek/deepseek-v4-flash",ai_provider="SandBase",operators=["deepseek/deepseek-v3.2","deepseek/deepseek-v4-pro"])
                    route.fulfill(json=data)
                sent=[]
                def mock_reply(route):
                    sent.append(route.request.post_data_json)
                    route.fulfill(json={"ai":True,"text":"Совместный ответ", "source":"SandBase / deepseek/deepseek-v4-flash",
                                       "opinions":[{"model":"deepseek/deepseek-v3.2","text":"Технический разбор","ok":True},
                                                   {"model":"deepseek/deepseek-v4-pro","text":"Мнение второй модели","ok":True}]})
                p.route("**/api/state",state_with_models)
                p.route("**/api/assistant",mock_reply)
                p.evaluate("() => refresh(true)")
                p.locator("[data-action=new-chat]").click()
                expect(p.locator("#reasoning-mode")).to_have_count(0)
                expect(p.locator("#privacy-tip")).to_contain_text("Не вводите персональные данные.")
                p.locator("#ask-text").fill("Вопрос основной модели")
                p.locator("#ask-text").press("Enter")
                expect(p.locator(".bot-text")).to_contain_text("Совместный ответ")
                assert len(sent)==1 and sent[0]["external"] and sent[0]["advisers"]=="main"
                expect(p.locator("details.opinion")).to_have_count(2)
                p.locator("details.opinion summary").last.click()
                expect(p.locator("details.opinion div").last).to_be_visible()
                p.locator("#ask-text").fill("Второе мнение по диагностике")
                p.locator("#ask-text").press("Enter")
                expect(p.locator(".turn")).to_have_count(2)
                assert len(sent)==2 and sent[-1]["advisers"]=="all"
                p.unroute("**/api/assistant",mock_reply)
                p.unroute("**/api/state",state_with_models)
                p.evaluate("() => refresh(true)")
                print("PASS one main reply, two expandable opinions and request count with simulated API",flush=True)
                expect(p.locator("#nav [data-page=team]")).to_have_count(0)
                navigate("Настройки")
                expect(p.locator("#budget-form")).to_have_count(0)
                expect(p.locator("#profile-form")).to_have_count(0)
                navigate("Профиль")
                p.locator("#profile-form [name=display]").fill("Тест")
                expect(p.locator("#profile-form [name=title]")).to_have_count(0)
                p.locator("#profile-form button").click()
                expect(p.locator("#subtitle .account-name")).to_have_text("Тест")
                expect(p.locator("#subtitle small")).to_have_text("Куратор")
                expect(p.locator("[data-action=director-mode]")).to_have_count(0)
                expect(p.locator("#member-form")).to_have_count(0)
                idle()
                p.locator("#orb").click()
                p.locator("#mini-text").fill("Сколько устройств?")
                p.locator("#mini-text").press("Enter")
                expect(p.locator("#mini-log")).to_contain_text("Готовы")
                p.locator("#hide-mini").click()
                print("PASS mini chat",flush=True)
                for color in ("dark","light","sakura","mint","dark"):
                    p.locator(".swatch[data-id="+color+"]").click()
                    expect(p.locator("html")).to_have_attribute("data-theme",color)
                    idle()
                    check_spacing(p)
                    navigate("Агенты")
                    check_selection("#nav .active","#nav [data-page=devices]")
                    check_selection(".chip[aria-pressed=true]",".chip[aria-pressed=false]")
                    for width in (350,390,800,1024,1440):
                        p.set_viewport_size({"width":width,"height":844})
                        check_spacing(p)
                    navigate("Профиль")
                    if color in ("sakura","mint"):
                        src="/static/ray-"+color+".webp"
                        expect(p.locator("#orb img")).to_have_attribute("src",src)
                        navigate("Обзор")
                        expect(p.locator("#hero-ray #orb")).to_be_visible()
                        check_spacing(p)
                        assert p.locator("#hero-ray img").evaluate("async img=>{await img.decode();return img.naturalWidth===512}")
                        p.locator("#orb").click()
                        expect(p.locator("#mini")).to_be_visible()
                        expect(p.locator("#mini .tiny-face img")).to_have_attribute("src",src)
                        p.locator("#hide-mini").click()
                        navigate("Помощник")
                        p.locator('#chat-tools [data-action="new-chat"]').click()
                        expect(p.locator(".chat-welcome .ray-art")).to_have_attribute("src",src)
                        for width in (350,390,1024,1440):
                            p.set_viewport_size({"width":width,"height":844})
                            check_spacing(p)
                            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),(width,color)
                        navigate("Профиль")
                navigate("Настройки")
                expect(p.locator("#members .account-static strong")).to_have_text("Тест")
                expect(p.locator("#members .account-static p")).to_have_text("Куратор")
                expect(p.locator("#members")).not_to_contain_text("railway-admin")
                expect(p.locator("#model-summary")).not_to_contain_text("Подключение не подтверждено")
                print("PASS single profile label and no service ID or version footer",flush=True)
                def create_user(role,name):
                    p.locator("#member-form select").select_option(role)
                    p.locator("#member-form [name=username]").fill(name)
                    p.locator("#member-form [name=display]").fill("Имя")
                    key=secrets.token_urlsafe(16)
                    p.locator("#member-form [name=password]").fill(key)
                    p.locator("#member-form button").click()
                    expect(p.locator("#members")).to_contain_text(name)
                    idle()
                    return key
                key=create_user("curator","QA-CURATOR")
                pupil=create_user("student","QA-STUDENT")
                print("PASS theme switching, no employee chat and role-specific credentials",flush=True)
                for width in (1440,1024,390,350):
                    p.set_viewport_size({"width":width,"height":844})
                    assert p.locator("#subtitle").evaluate("""el=>{
                        const name=el.querySelector('.account-name').getBoundingClientRect();
                        const role=el.querySelector('small').getBoundingClientRect();
                        return name.height>0 && name.bottom<=role.top && role.right<=innerWidth
                    }"""),width
                    for title in ["Обзор","Устройства","Агенты","Инциденты","Готовность","Профиль","Настройки","Помощник","Журнал"]:
                        navigate(title)
                        expect(p.locator("#page-title")).to_have_text(title)
                        assert p.evaluate("document.documentElement.scrollWidth <= window.innerWidth+1"),(width,title)
                        check_spacing(p)
                        if title=="Профиль":
                            p.locator("#logout").hover()
                            assert p.evaluate("""()=>{
                                const profile=document.querySelector('#subtitle'), exit=document.querySelector('#logout');
                                const a=profile.getBoundingClientRect(), b=exit.getBoundingClientRect();
                                const gap=innerWidth<=800 ? b.left-a.right : b.top-a.bottom;
                                return gap>=7.5 && getComputedStyle(profile).backgroundColor!==getComputedStyle(exit).backgroundColor
                            }"""),width
                        if title=="Помощник":
                            expect(p.locator("#ask-text")).to_be_visible()
                            expect(p.locator(".composer .send")).to_be_in_viewport()
                            centered(".composer .send")
                            centered(".composer .attach-lesson")
                            assert p.locator(".context-bar").evaluate("e=>getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)'")
                            assert p.evaluate("""() => {
                                const rect=s=>document.querySelector(s).getBoundingClientRect();
                                const a=rect('.conversation'),b=rect('#assistant-form'),c=rect('.send');
                                return Math.abs(a.x+a.width/2-b.x-b.width/2)<2 && Math.abs(c.width-c.height)<1
                            }"""),width
                        if title=="Настройки":
                            expect(p.locator("#member-form")).to_be_visible()
                print("PASS nine pages at four desktop, tablet and mobile widths",flush=True)
                navigate("Агенты")
                p.locator(".agent-row [data-action=device][data-id=QA-01]").click()
                p.locator("dialog [data-action=detach]").click()
                expect(p.locator("dialog [data-action=detach]")).to_have_count(0)
                idle();close()
                try:request("/api/agent/QA-01/telemetry",agent,sample())
                except urllib.error.HTTPError as ex:assert ex.code==401
                else:raise AssertionError("Detached agent still reporting")
                p.locator("#logout").click()
                p.locator("#username").fill("QA-CURATOR")
                p.locator("#key").fill(key);p.locator("#login-form button").click()
                expect(p.locator("#shell")).to_be_visible()
                expect(p.locator("#nav [data-page=agents]")).to_have_count(1)
                navigate("Устройства")
                expect(p.locator("#register-form")).to_be_visible()
                p.locator("#view [data-action=device][data-id=QA-01]").click()
                expect(p.locator("dialog")).to_contain_text("Управление агентом")
                p.locator("dialog [data-action=remove]").click()
                expect(p.locator("dialog")).not_to_be_visible()
                expect(p.locator("#view [data-action=device][data-id=QA-01]")).to_have_count(0)
                idle()
                print("PASS revoked device archived by curator",flush=True)
                p.locator("#logout").click()
                p.locator("#username").fill("QA-STUDENT")
                p.locator("#key").fill(pupil);p.locator("#login-form button").click()
                expect(p.locator("#page-title")).to_have_text("Мой ноутбук")
                p.reload()
                expect(p.locator("#page-title")).to_have_text("Мой ноутбук")
                expect(p.locator("#nav button")).to_have_count(2)
                expect(p.locator("#orb")).not_to_be_visible()
                expect(p.locator("#link-form")).to_have_count(0)
                expect(p.locator("#nav [data-page=agents]")).to_have_count(0)
                expect(p.locator("#view")).not_to_contain_text("QA-01")
                navigate("Настройки")
                expect(p.locator("#member-form")).to_have_count(0)
                expect(p.locator("html")).to_have_attribute("data-theme","light")
                for color in ("sakura","mint","dark","light"):
                    p.locator(".swatch[data-id="+color+"]").click()
                    expect(p.locator("html")).to_have_attribute("data-theme",color)
                    idle()
                    check_spacing(p)
                    check_selection("#nav .active","#nav [data-page=student]")
                p.locator("#logout").click()
                p.locator("#key").fill(admin);p.locator("#login-form button").click()
                expect(p.locator("html")).to_have_attribute("data-theme","dark")
                print("PASS revoked device blocked, restored theme, curator management and private student view",flush=True)
                navigate("Настройки")
                p.locator("[data-action=edit-role][data-id=QA-STUDENT]").click()
                expect(p.locator("#role-form option")).to_have_count(2)
                p.locator("#role-form select").select_option("curator")
                p.locator("#role-form button").click()
                expect(p.locator("#role-form")).to_have_count(0)
                idle()
                p.locator("#logout").click()
                p.locator("#username").fill("QA-STUDENT")
                p.locator("#key").fill(pupil)
                p.locator("#login-form button").click()
                expect(p.locator("#page-title")).to_have_text("Обзор")
                expect(p.locator("#nav [data-page=agents]")).to_have_count(1)
                print("PASS two roles and same login",flush=True)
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
            pc=next(x for x in request("/api/state",admin)["devices"] if x["id"]=="QA-02")
            assert 0<=pc["ram_available"]<=pc["ram_total"] and 0<=pc["disk_free"]<=pc["disk_total"]
            print("PASS actual agent sends one real sample; no service installation",flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
    assert not Path(tmp).exists()
    print("PASS isolated browser, agent, server, and temporary files cleaned",flush=True)
if __name__=="__main__":main()
