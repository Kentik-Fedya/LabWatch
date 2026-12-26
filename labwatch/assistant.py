"""Approved providers, encrypted dashboard settings and scoped diagnostics."""
import base64
import json
import re
import threading
import time
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from .budget import Budget
from .ai import AIConfig, Advisor, PRESETS
from .store import Fault

PROVIDERS = {p[0]: p[1:] for p in PRESETS if p[1]}
# A secret must not enter conversation history or be forwarded as a user question.
# Only credential-shaped strings match. Long hashes, SHAs and ordinary identifiers
# are legitimate code discussion, so a bare long token is rejected only when it
# mixes upper case, lower case and digits the way secrets.token_urlsafe output does.
SECRET = re.compile("|".join((
    r"\b(?:sk-|gsk_|LW-|AIza)[A-Za-z0-9._-]{8,}",
    r"(?i:\bbearer)\s+[A-Za-z0-9._=/+-]{16,}",
    r"(?i:\b(?:api[_-]?key|access[_-]?token|password|passwd|secret)\s*[:=]\s*['\"]?)[^\s'\"]{8,}",
    r"(?=[A-Za-z0-9_-]*[a-z])(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{40,}",
)))

def clean_message(text):
    text = text.strip()
    if not text:
        raise Fault(422, "Введите сообщение")
    if SECRET.search(text):
        raise Fault(422, "Похоже на ключ доступа. Уберите его из сообщения.")
    return text

def public_models():
    return [{"name":name,"suggested":value[-1]} for name,value in PROVIDERS.items()]

def from_preset(name,model,key):
    if name not in PROVIDERS:
        raise Fault(422,"Выберите провайдера из списка")
    base,protocol,field,default=PROVIDERS[name]
    try:
        return AIConfig(name,base,model.strip() or default,key.strip(),protocol,field)
    except ValueError:
        raise Fault(422,"Проверьте ключ и ID модели. Используйте ID из каталога провайдера.") from None

def operators_for(cfg):
    if not cfg:return []
    defaults={"SandBase":["deepseek/deepseek-v4-pro","deepseek/deepseek-v3.2"],
              "DeepSeek":["deepseek-v4-pro","deepseek-v3.2"],
              "OpenRouter":["deepseek/deepseek-v4-pro","deepseek/deepseek-v3.2"]}
    return [x for x in defaults.get(cfg.provider,[]) if x!=cfg.model]

def checked_operators(cfg,models):
    names=operators_for(cfg) if models is None else [x.strip() for x in models if x.strip()]
    if cfg.model in names or len(set(names))!=len(names) or len(names)>2:
        raise Fault(422,"Укажите разные модели для основной и дополнительных ролей.")
    for name in names+[cfg.model]:
        if SECRET.search(name) or cfg.api_key in name:
            raise Fault(422,"В поле модели нужен её публичный ID.")
        from_preset(cfg.provider,name,cfg.api_key)
    return names

class ModelSettings:
    """One cloud process. Never return credentials or write unverified settings."""
    def __init__(self,store,default,master=None):
        self.store=store
        self.default=default
        self.advisor=Advisor(default)
        self.operators=operators_for(default)
        self.guard=threading.RLock()
        self.cipher=None
        self.origin="env" if default else "off"
        self.last_check=None
        self.last_failure=None
        self.last_attempt=float("-inf")
        if not master:
            return
        self.budget=Budget(store)
        self.advisor.budget=self.budget
        derived=HKDF(algorithm=hashes.SHA256(),length=32,salt=None,
                     info=b"LabWatch model settings v1").derive(master.encode())
        self.cipher=Fernet(base64.urlsafe_b64encode(derived))
        with store.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS model_settings (id INTEGER PRIMARY KEY CHECK(id=1), value BLOB NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS model_response (id INTEGER PRIMARY KEY CHECK(id=1), at REAL NOT NULL, ok INTEGER NOT NULL)")
            row=c.execute("SELECT value FROM model_settings WHERE id=1").fetchone()
            status=c.execute("SELECT at,ok FROM model_response WHERE id=1").fetchone()
        if row:
            try:
                payload=json.loads(self.cipher.decrypt(bytes(row[0])))
                # Endpoints are not stored or supplied by the browser.
                keys=payload.pop("specialists",{}) if payload else {}
                ops=payload.pop("operators",None) if payload else None
                saved=from_preset(**payload) if payload else None
                self.operators=checked_operators(saved,ops) if saved else []
                self.advisor=Advisor(saved)
                self.advisor.specialists=keys
                self.advisor.budget=self.budget
                self.origin="panel" if saved else "off"
                if saved and status:
                    self._set_status(status["at"],status["ok"])
            except (InvalidToken,ValueError,TypeError,Fault):
                self.origin="locked"
                self.operators=[]
                self.advisor=Advisor()
                self.advisor.budget=self.budget

    @property
    def public(self):
        return self.advisor.public | (self.budget.state() if self.cipher else {}) | {"ai_origin":self.origin,"ai_checked_at":self.last_check,"ai_failed_at":self.last_failure,
                                     "ai_editable":self.cipher is not None,"operators":list(self.operators)}

    def _set_status(self,stamp,ok):
        self.last_check=stamp if ok else None
        self.last_failure=None if ok else stamp

    def record_response(self,advisor,result):
        # Local rules, budget limits and busy responses never contacted the provider.
        if not result.get("calls") and not result.get("ai"):return
        with self.guard:
            if advisor is not self.advisor or not advisor.config:return
            stamp=self.store.clock()
            ok=bool(result.get("ai"))
            if self.origin=="panel":
                with self.store.tx() as c:
                    c.execute("INSERT OR REPLACE INTO model_response VALUES(1,?,?)",(stamp,int(ok)))
            self._set_status(stamp,ok)

    def import_roles(self,marker,keys):
        """One-time server-side setup. No retries on rejection and no prompt data."""
        if not self.cipher or not re.fullmatch(r"[a-z0-9-]{8,48}",marker) or len(keys)!=4:return
        if any(not key or self.store.is_internal_key(key) for key in keys):return
        with self.store.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS ai_setup(marker TEXT PRIMARY KEY)")
            if not c.execute("INSERT OR IGNORE INTO ai_setup VALUES(?)",(marker,)).rowcount:return
        models=["deepseek/deepseek-v4-flash","deepseek/deepseek-v4-pro","deepseek/deepseek-v3.2","deepseek/deepseek-v4-flash"]
        roles=["main",models[1],models[2],"incident"]
        try:
            configs=[from_preset("SandBase",m,k) for m,k in zip(models,keys)]
        except Fault:
            print("LabWatch roles: invalid configuration",flush=True)
            return
        from concurrent.futures import ThreadPoolExecutor
        def verify(cfg):
            probe=Advisor(cfg)
            # Reserve in a deterministic order before launching each request.
            return probe.chat({"question":"Тест без данных школы. Что сделать при заряде 15%? Одно предложение."})
        with self.guard,ThreadPoolExecutor(max_workers=4) as pool:
            jobs={}
            pending={}
            for role,cfg in zip(roles,configs):
                if self.budget.reserve(1):
                    pending[role]=cfg.api_key
                    print("LabWatch role",role,"pending until first use within budget",flush=True)
                    continue
                jobs[role]=pool.submit(verify,cfg)
            good={}
            for role,job in jobs.items():
                try:result=job.result()
                except Exception:result={}
                reason=result.get("reason","")
                status="OK" if result.get("ai") else next((x for x in ("401","403","402","429","404","400","500","503") if x in reason),"unavailable")
                print("LabWatch role",role,status,flush=True)
                if result.get("ai"):good[role]=keys[roles.index(role)]
            if "main" not in good:return
            cfg=configs[0]
            good.pop("main")
            good.update(pending)
            names=[m for m in models[1:3] if m in good]
            self._save(cfg,"server-admin",names,good)
            advisor=Advisor(cfg)
            advisor.specialists=good
            advisor.budget=self.budget
            self.advisor=advisor
            self.operators=names
            self.origin="panel"
            print("LabWatch roles saved: main=1 consultants=%d incident=%d"%(len(names),int("incident" in good)),flush=True)

    def startup_check(self,marker):
        """One explicit, durable check per operator-selected marker. Never log response text."""
        if not marker or not self.cipher:return
        live_chat=marker.startswith(("chat-","main-"))
        if self.origin!="env" and not live_chat:return
        if self.origin not in ("env","panel") or not self.advisor.config:
            print("LabWatch AI check: configuration "+self.origin,flush=True)
            return
        with self.store.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS api_check (id INTEGER PRIMARY KEY, marker TEXT, checked REAL, ok INTEGER)")
            row=c.execute("SELECT marker,checked,ok FROM api_check WHERE id=1").fetchone()
            if row and row["marker"]==marker:
                # The marker prevents a repeat request. It can predate the current credentials.
                return
            c.execute("INSERT OR REPLACE INTO api_check VALUES (1,?,?,0)",(marker,self.store.clock()))
        advisor=self.advisor
        models=self.operators if marker.startswith("fleet-") else []
        if live_chat:
            print("LabWatch AI chat configuration:",self.origin,"main",self.advisor.config.model,"consultants",len(self.operators),flush=True)
            result=advisor.chat({"question":"Тестовый пример. У ноутбука заряд 15 процентов. Дай короткий совет перед уроком в одном предложении."},[] if marker.startswith("main-") else self.operators)
        else:
            result=advisor.probe(advisor.config,models)
        for option in result.get("opinions",[]):
            print("LabWatch operator check:",option["model"],"OK" if option["ok"] else option["text"],flush=True)
        stamp=self.store.clock()
        with self.store.tx() as c:
            c.execute("UPDATE api_check SET checked=?,ok=? WHERE id=1 AND marker=?",(stamp,int(result["ai"]),marker))
        self.record_response(advisor,result)
        print("LabWatch AI check:", "OK" if result["ai"] else result["reason"],flush=True)

    def _save(self,cfg,actor,operators=None,specialists=None):
        if not self.cipher:
            raise Fault(403,"Настройки доступны в облачной панели администратора")
        value={"name":cfg.provider,"model":cfg.model,"key":cfg.api_key,"operators":operators} if cfg else {}
        if specialists and cfg:value["specialists"]=specialists
        body=self.cipher.encrypt(json.dumps(value).encode())
        stamp=self.store.clock() if cfg else None
        with self.store.tx() as c:
            c.execute("INSERT OR REPLACE INTO model_settings(id,value) VALUES(1,?)",(body,))
            # _save is called only after the candidate has answered, or on disconnect.
            c.execute("DELETE FROM model_response")
            if cfg:c.execute("INSERT INTO model_response VALUES(1,?,1)",(stamp,))
            self.store._log(c,actor,"model_changed",None,cfg.provider if cfg else "Отключено")
        self._set_status(stamp,True)

    def change(self,actor,cfg=None,*,disable=False,operators=None):
        if not self.guard.acquire(blocking=False):
            raise Fault(409,"Проверка уже идёт")
        try:
            if disable:
                self._save(None,actor)
                self.advisor=Advisor()
                self.advisor.budget=self.budget
                self.operators=[]
                self.origin="off"
                self.last_check=None
                return {"ok":True,"message":"ИИ отключён. Сохранённый в кабинете ключ удалён."}
            candidate=cfg or self.advisor.config
            if not candidate:
                raise Fault(409,"Сначала добавьте ключ и модель")
            if cfg and not self.cipher:
                raise Fault(403,"Измените настройки на сервере")
            if time.monotonic()-self.last_attempt<5:
                raise Fault(429,"Повторите проверку через 5 секунд")
            self.last_attempt=time.monotonic()
            names=checked_operators(candidate,operators) if cfg else self.operators
            result=self.advisor.probe(candidate,names if operators is not None or not cfg else [])
            if not cfg or candidate==self.advisor.config:self.record_response(self.advisor,result)
            if not result["ai"]:
                raise Fault(502,result["reason"])
            failed=next((x for x in result.get("opinions",[]) if not x["ok"]),None)
            if failed:raise Fault(502,failed["model"]+" · "+failed["text"])
            if cfg:
                self._save(cfg,actor,names)
                self.operators=names
                self.advisor=Advisor(cfg)
                self.advisor.budget=self.budget
                self.origin="panel"
            return {"ok":True,"provider":candidate.provider,"model":candidate.model,
                    "message":"Модель ответила. Настройки сохранены." if cfg else "Модель ответила на проверочный запрос."}
        finally:
            self.guard.release()

def assistant_reply(advisor, snap, device_id, question, external, history, operators=(), prior_answers=(), recent_actions=(), recent_commands=()):
    question=clean_message(question)
    counts=snap["counts"]
    context={"summary":counts}
    local=[]
    current=[]
    if device_id:
        device=next((x for x in snap["devices"] if x["id"]==device_id),None)
        if not device:
            raise Fault(404,"Устройство не найдено")
        current=[x for x in snap["incidents"] if x["device_id"]==device_id and x["resolved"] is None]
        context["device"]={k:device[k] for k in ("state","issued","fresh","cpu","ram","disk","battery","charging","cache_ok","enabled")}
        context["device"].update({k:device.get(k) for k in ("windows_version","uptime","temperature","disk_health","network","software") if device.get(k) is not None})
        context["issues"]=[x["kind"] for x in current]
        if device["fresh"]:
            summary=" · ".join(f"{label} {device[k]:.0f}%" for k,label in
              (("cpu","CPU"),("ram","RAM"),("disk","Диск"),("battery","Заряд")) if device[k] is not None)
            local.append(f"{device_id} · {summary}")
            for label,total,free in (("ОЗУ","ram_total","ram_available"),("Диск","disk_total","disk_free")):
                if device.get(total) and device.get(free) is not None:
                    line=f"{label} · доступно {device[free]/2**30:.1f} из {device[total]/2**30:.1f} ГиБ"
                    local.append(line)
                    context["device"][total+"_gib"]=round(device[total]/2**30,2)
                    context["device"][free+"_gib"]=round(device[free]/2**30,2)
            if device["charging"] is not None:
                local.append("Питание подключено." if device["charging"] else "Работает от батареи.")
        else:
            local.append(f"{device_id} · Свежего замера нет.")
        if device.get("windows_version"):
            local.append("Windows: "+device["windows_version"]+("." if not device.get("software") else "."))
        if device.get("uptime") is not None:
            sec=device["uptime"];days,rest=divmod(sec,86400);hours,rest=divmod(rest,3600)
            local.append("Время работы: "+(f"{days} д {hours} ч" if days else f"{hours} ч {rest//60} мин")+".")
        if device.get("temperature") is not None:
            local.append(f"Температура: {device['temperature']:.1f} °C.")
        if device.get("disk_health"):
            health={"healthy":"в норме","warning":"предупреждение","unhealthy":"неисправен","unknown":"нет данных"}.get(device["disk_health"],device["disk_health"])
            local.append("SMART диска: "+health+".")
        if device.get("network") is not None:
            local.append("Сеть на ПК: "+(("доступна." if device["network"] else "недоступна.")))
        if device.get("software"):
            names=device["software"]
            local.append("Установленные программы ("+str(len(names))+"): "+", ".join(names[:20])+("…" if len(names)>20 else "")+".")
            context["device"]["software"]=names[:50]
        if device.get("system_events"):
            ev=device["system_events"]
            fmt=lambda v: "нет доступа" if v is None else str(v)+("+" if v==30 else "")
            local.append(f'Windows за 24 часа к последней проверке: сбои питания — {fmt(ev["restarts"])}, ошибки диска — {fmt(ev["disk"])}, сбои приложений — {fmt(ev["crashes"])}.')
            context["events_at_last_check"]=ev
        if device["issued"]:
            local.append("Ноутбук уже выдан. Возврат доступен даже без связи.")
        if device["state"]=="unknown":
            local.append("Ждём первый замер. После установки проверьте сеть и состояние службы LabWatch. Если файл не скачали или код истёк, администратор может выбрать «Подключить заново».")
        elif device["state"]=="paused":
            local.append("Сбор приостановлен. Администратор может возобновить его в карточке агента.")
        elif device["state"] in ("sleep_expected","waking"):
            local.append("Последнее событие питания — сон или пробуждение. Дождитесь актуального замера.")
        elif device["state"]=="ready":
            local.append("По доступным показателям ноутбук готов к выдаче.")
        for inc in current:
            info=Advisor().explain(inc["kind"],inc["diagnosis"],{})
            local.append(info["text"].split("\n\nВнешний ИИ")[0])
        if recent_commands:
            latest=recent_commands[0]
            local.append(f"Последняя команда: {latest['status']}"+(f", код {latest['exit_code']}" if latest.get("exit_code") is not None else ""))
    else:
        local.append(f'Готовы {counts["ready"]} из {counts["total"]}. Выдано {counts["issued"]}. Открытых инцидентов {counts["incidents"]}.')
        if not counts["total"]:
            local.append("Нажмите «Добавить устройство», укажите ID и кабинет. Скачайте индивидуальный файл для Windows. Код установки уже в нём.")
        else:
            choices=[d["id"] for d in snap["devices"] if d["state"]=="ready"]
            if choices: local.append("Можно выдать — "+", ".join(choices[:12])+".")
            current=[i for i in snap["incidents"] if i["resolved"] is None]
            context["issues"]=[i["kind"] for i in current[:20]]
            local.extend(i["device_id"]+" — "+i["title"]+"." for i in current[:5])
    if re.search(r"выда|верну|возвра|взят",question.lower()):
        local.append("Ученик открывает QR на ноутбуке и нажимает «Взять ноутбук». В конце работы нажимает «Сдать». История доступна на карточке «Выданы».")
    if "готов" in question.lower():
        local.append("В разделе «Готовность» выберите кабинет, количество и минимальный заряд.")
    brief={"text":"\n".join(local),"ai":False,"source":"Сводка LabWatch",
           "incidents":[i["id"] for i in current[:5]]}
    if not external: return brief
    if not advisor.config:
        return brief | {"reason":"Внешняя модель не подключена."}
    # Never send staff history, borrower identifiers, room names, labels or logs.
    # Limit context to this thread and mask known identifiers in typed text.
    known={d["id"] for d in snap["devices"]}|{l["borrower"] for l in snap["loans"]}
    def masked(t, check=True):
        result=clean_message(t) if check else t.strip()
        for code in sorted(known,key=len,reverse=True):
            result=re.sub(r"(?<![\w-])"+re.escape(code)+r"(?![\w-])","[код]",result,flags=re.I)
        return result
    context["question"]=masked(question)
    context["recent_questions"]=[masked(x) for x in history[-4:]]
    if prior_answers:context["recent_answers"]=[masked(x[:2000],False) for x in prior_answers[-3:]]
    if recent_actions:
        # Results of built-in commands (checks, install plans) are facts the
        # model may restate, not instructions it may extend.
        context["recent_actions"]=[{"source":a["source"],"text":masked(a["text"][:600],False)} for a in recent_actions[-3:]]
    if recent_commands:
        context["recent_commands"]=[{"status":c["status"],"exit_code":c.get("exit_code")} for c in recent_commands[:3]]
    response=advisor.chat(context,operators)
    if not response.get("ai"):
        brief["source"]="Сводка LabWatch · ИИ не ответил"
    return brief | response
