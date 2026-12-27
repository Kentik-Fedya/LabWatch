"""Approved ZIP editions and separately confirmed interactive WinGet plans."""
from pathlib import Path
from urllib.parse import urlparse
import re, uuid, json
from typing import Annotated,Literal
from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field
from .errors import Fault
from . import catalog

PACKAGES={
    "vscode":("Visual Studio Code",("vs code","vscode","visual studio code","вс код","вскод")),
    "python":("Python 3.13",("python","python 3.13","питон","пайтон")),
    "7zip":("7-Zip",("7zip","7 zip","7-zip")),
    "git":("Git",("git","гит")),
    "vlc":("VLC",("vlc","vlc media player")),
}
CODES=set(PACKAGES)|{"upgrade-"+key for key in PACKAGES}

# Shared with the compiled client. A pending approval can never change its archive.
EDITIONS={"zip:"+k+":"+v["hash"]: v for k,v in
          json.loads((Path(__file__).resolve().parents[1]/"native/apps.json").read_text("utf-8")).items()}
BY_TITLE={name.casefold():k for k,v in EDITIONS.items() for name in [v["title"],*v["aliases"]]}

def portable_pending(c,d,store,now):
    row=c.execute("""SELECT j.id,p.code FROM software_jobs j JOIN workplans p ON j.plan=p.id
          WHERE j.device=? AND j.binding=? AND j.state='waiting' AND p.confirmed=1
          AND p.code LIKE 'zip:%' AND j.changed>=? ORDER BY j.changed,j.id LIMIT 1""",
          (d["id"],d["token_hash"],now-86400)).fetchone()
    if row and supported(row["code"],d) and eligible(c,d,store) and slot(c,now):
        return dict(row)

def slot(c,now):
    # Bound concurrent downloads across the school.
    return c.execute("SELECT COUNT(*) FROM software_jobs WHERE state='running' AND changed>=?",(now-3600,)).fetchone()[0]<4

# The server and the interactive tool validate a single exact WinGet selector.
# No URLs, paths, arbitrary arguments, or commands cross this boundary.
PRODUCT = re.compile(r"[A-Za-z0-9А-Яа-яЁё][A-Za-z0-9А-Яа-яЁё .+#_-]{0,59}")
PACKAGE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_+-]*(?:[.][A-Za-z0-9][A-Za-z0-9_+-]*)+")
def supported(code,d):
    if code.startswith("zip:"):
        return code in EDITIONS and d["agent_version"] in ("0.9.2","0.9.3")
    if code=="manual":return True
    if code in CODES:return not code.startswith("upgrade-") or supports_upgrade(d)
    field,_,value=code.removeprefix("upgrade-").partition(":")
    try:version=tuple(map(int,(d["agent_version"] or "").split(".")))
    except ValueError:return False
    return (version>=(0,9,0) and bool(PRODUCT.fullmatch(value)) and " --" not in value
            and (field=="name" or field=="id" and bool(PACKAGE_ID.fullmatch(value))))

def supports_upgrade(d):
    try:return tuple(map(int,(d["agent_version"] or "").split(".")))>=(0,8,5)
    except ValueError:return False

def init(c):
    c.executescript("""
      CREATE TABLE IF NOT EXISTS workplans(
       id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL, code TEXT NOT NULL,
       label TEXT NOT NULL, targets TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS software_jobs(
       id TEXT PRIMARY KEY, plan TEXT NOT NULL REFERENCES workplans(id),
       device TEXT NOT NULL REFERENCES devices(id), binding TEXT, state TEXT NOT NULL, changed REAL NOT NULL);
      CREATE INDEX IF NOT EXISTS software_device ON software_jobs(device,state);
      CREATE TRIGGER IF NOT EXISTS revoke_editions AFTER UPDATE OF token_hash,active ON staff
      WHEN OLD.token_hash<>NEW.token_hash OR NEW.active=0
      BEGIN
        UPDATE software_jobs SET state='unconfirmed' WHERE state='running'
            AND plan IN (SELECT id FROM workplans WHERE owner=OLD.id AND code LIKE 'zip:%');
      END;
      CREATE TRIGGER IF NOT EXISTS retire_plans AFTER UPDATE OF token_hash,active ON staff
      WHEN OLD.token_hash<>NEW.token_hash OR NEW.active=0
      BEGIN
        DELETE FROM workplans WHERE owner=OLD.id AND confirmed=0;
        UPDATE software_jobs SET state='cancelled' WHERE state IN ('waiting','manual')
           AND plan IN (SELECT id FROM workplans WHERE owner=OLD.id);
      END;
    """)

def expire(c,now):
    c.execute("DELETE FROM workplans WHERE confirmed=0 AND created<=?",(now-300,))
    c.execute("UPDATE software_jobs SET state='expired' WHERE state IN ('waiting','manual') AND changed<?",(now-86400,))
    c.execute("UPDATE software_jobs SET state='unconfirmed' WHERE state='running' AND changed<?",(now-3600,))
    c.execute("DELETE FROM software_jobs WHERE changed<?",(now-30*86400,))
    c.execute("DELETE FROM workplans WHERE created<? AND NOT EXISTS(SELECT 1 FROM software_jobs j WHERE j.plan=workplans.id)",(now-30*86400,))

def installing(c,device):
    return c.execute("SELECT 1 FROM software_jobs WHERE device=? AND state='running'",(device,)).fetchone()

def eligible(c,d,store):
    return bool(d and d["kind"]=="real" and d["token_hash"] and not d["paused"]
                and not store._command_active(c,d["id"]) and not store._loan(c,d["id"]) and not store._job(c,d["id"]) and not installing(c,d["id"]))

def select_targets(c,target):
    devices=c.execute("SELECT * FROM devices WHERE retired_at IS NULL AND kind='real' ORDER BY id").fetchall()
    group=re.fullmatch(r"(?:все|всё|всех|all)(?:\s+(?:пк|ноутбуки|ноутбуках|компьютеры|устройства|компьютерах|машины|pcs))?",target)
    if not group:
        ids=[i.strip().upper() for i in target.split(",")]
        room=re.sub(r"^кабинет(?:е|а)?\s+","",target)
        if set(ids).issubset({d["id"] for d in devices}):
            devices=[d for d in devices if d["id"] in ids]
        elif re.match(r"^кабинет(?:е|а)?\s+",target):
            devices=[d for d in devices if d["room"].casefold() in (room,"кабинет "+room)]
        else:raise Fault(404,"Не найден точный ID. Укажите ID из «Устройств», кабинет или «все ПК».")
    if not devices:raise Fault(409,"В выбранной группе нет зарегистрированных ПК.")
    return devices

def preview(store,owner,q,selected):
    match=re.fullmatch(r"(?i)(?:луч,?\s+)?(?:пожалуйста,?\s+)?(установи(?:ть|те)?|поставь(?:те)?|скачай(?:те)?|install|обнови(?:ть|те)?|upgrade|update)\s+(?:(?:программу|приложение|пакет)\s+)?(.+?)\s*[.!?]?",q.strip())
    if not match:return None
    chunks=re.split(r"(?i)\s+(?:на|в|всем|on)\s+",match.group(2),maxsplit=1)
    raw=chunks[0].strip(' «»"')
    if re.search(r"(?i)(?:^|\s)(?:драйвер\w*|агент\w*|labwatch|сам себя|себя|drivers?)(?:\s|$)",raw):
        raise Fault(409,"Для драйверов и обновления службы нужен настроенный канал управления Windows. Задание не отправлено.")
    if not PRODUCT.fullmatch(raw) or " --" in raw:
        raise Fault(422,"Укажите только название программы и цель. Например, «Установи VS Code на PC-01».")
    key=next((k for k,(_,aliases) in PACKAGES.items() if raw.casefold() in aliases),"manual")
    label=PACKAGES[key][0] if key in PACKAGES else raw
    package,choices=catalog.find(raw)
    if key=="manual":
        if not package and choices and raw.casefold() not in BY_TITLE:
            raise Fault(422,"Уточните ID программы. Найдены варианты — "+", ".join(choices))
        key="id:"+package if package else ("id:" if PACKAGE_ID.fullmatch(raw) else "name:")+raw
    upgrade=match.group(1).casefold().startswith(("обнов","up"))
    if upgrade:
        label="Обновление "+label
        key="upgrade-"+key
    target=chunks[1].strip().casefold() if len(chunks)>1 else (selected or "").casefold()
    target=re.sub(r"^(?:пк|компьютер|ноутбук)\s+(?=[\w-]+$)","",target)
    if selected and target!=selected.casefold():
        raise Fault(409,"Команда относится к другой группе или ПК. Сначала смените выбор в чате.")
    if not target:
        raise Fault(422,"Выберите конкретный ПК или укажите цель в сообщении, например «на все ПК».")
    with store.tx() as c:
        now=store.clock(); expire(c,now)
        devices=select_targets(c,target)
        candidate=BY_TITLE.get(raw.casefold()) if not upgrade else None
        edition=None
        if candidate and any(supported(candidate,d) for d in devices):
            key=candidate
            edition=EDITIONS[key]
            label=edition["title"]+" "+edition["version"]
        elif key not in CODES and not any(supported(key,d) for d in devices):
            key="manual"  # retain the explicit manual fallback for legacy clients
        elif not package and not candidate and key not in CODES:
            raise Fault(404,"Программа не найдена в каталоге WinGet. Проверьте название или ID.")
        allowed=[];excluded=[]
        for d in devices:
            (allowed if eligible(c,d,store) and supported(key,d) else excluded).append(d["id"])
        if not allowed:raise Fault(409,"Нет доступных устройств. Для обновлений нужен агент 0.8.5+. Выданные, отключённые, занятые и приостановленные ПК исключены.")
        if c.execute("SELECT COUNT(*) FROM workplans WHERE owner=? AND confirmed=0",(owner,)).fetchone()[0]>=30:
            raise Fault(429,"Слишком много черновиков. Повторите через пять минут.")
        pid=uuid.uuid4().hex
        bindings={d["id"]:d["token_hash"] for d in devices if d["id"] in allowed}
        c.execute("INSERT INTO workplans VALUES(?,?,?,?,?,?,0)",(pid,owner,now,key,label,json.dumps(bindings)))
        return {"id":pid,"app":label,"targets":allowed,"excluded":excluded,"manual":key=="manual","expires":now+300,
                "automatic":bool(edition),"publisher_host":urlparse(edition["url"]).hostname if edition else None,
                "needs_update":bool(candidate and not edition),
                "location":location(key),"package":None if edition else package}

def location(code):
    if code not in EDITIONS:return None
    return "%ProgramFiles%\\LabWatch Apps\\"+code.split(":")[1]+"\\"+EDITIONS[code]["entry"].replace("/","\\")

def confirm(store,owner,pid):
    with store.tx() as c:
        now=store.clock();expire(c,now)
        p=c.execute("SELECT * FROM workplans WHERE owner=? AND id=? AND confirmed=0",(owner,pid)).fetchone()
        if not p:raise Fault(409,"План истёк, уже подтверждён или недоступен. Создайте новый.")
        names=json.loads(p["targets"])
        if not isinstance(names,dict) or not names:raise Fault(409,"Подготовьте новый план")
        for name,binding in names.items():
            d=store._device(c,name)
            if not eligible(c,d,store) or not supported(p["code"],d) or d["token_hash"]!=binding or c.execute("SELECT 1 FROM software_jobs j JOIN workplans p ON p.id=j.plan WHERE j.device=? AND p.label=? AND j.state IN ('waiting','manual','running')",(name,p["label"])).fetchone():
                raise Fault(409,"Состояние "+name+" изменилось или заявка уже существует. Проверьте список.")
            # Legacy manual jobs never leave the dashboard.
            mode="manual" if p["code"]=="manual" else "waiting"
            c.execute("INSERT INTO software_jobs VALUES (?,?,?,?,?,?)",(uuid.uuid4().hex,pid,name,d["token_hash"],mode,now))
        c.execute("UPDATE workplans SET confirmed=1 WHERE id=?",(pid,))
        store._log(c,"curator:"+owner,"software_plan",None,p["label"]+" "+str(len(names))+" ПК")
        return {"count":len(names)}

def records(store):
    with store.tx() as c:
        expire(c,store.clock())
        return [dict(r,automatic=r["code"].startswith("zip:"),location=location(r["code"])) for r in c.execute("""SELECT j.id,j.device,j.state,j.changed,p.label,p.owner,p.code
            FROM software_jobs j JOIN workplans p ON p.id=j.plan
            JOIN devices d ON d.id=j.device WHERE d.retired_at IS NULL
            ORDER BY (j.state IN ('waiting','running','manual')) DESC,j.changed DESC LIMIT 500""")]

ID=Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]
Device=Annotated[str,Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,31}$")]
class Body(BaseModel):model_config=ConfigDict(extra="forbid")
class Result(Body):
    id:ID
    status:Literal["start","finished","failed","declined","publish","network","integrity","storage"]
    code:Annotated[str,Field(max_length=200)]|None=None
class Decision(Body):
    decision:Literal["cancelled","verified"]

def routes(app,store,staff,agent_token):
    @app.get("/api/software")
    def listing(user:Annotated[dict,Depends(staff)]):
        from . import materials
        return {"materials":materials.records(store,user),"jobs":records(store),"catalog":[v["title"] for v in EDITIONS.values()]}

    @app.get("/api/software/{id}/progress")
    def progress(id:ID,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            expire(c,store.clock())
            rows=c.execute("""SELECT j.id,j.device,j.state FROM software_jobs j JOIN workplans p
                ON j.plan=p.id WHERE p.id=? AND p.owner=? AND p.confirmed=1 ORDER BY j.device""",(id,user["id"])).fetchall()
            from collections import Counter
            return {"counts":Counter(r["state"] for r in rows),"jobs":[dict(r) for r in rows]}

    @app.post("/api/software/{id}/confirm")
    def approve(id:ID,user:Annotated[dict,Depends(staff)]):
        return confirm(store,user["id"],id)

    @app.post("/api/software/{id}/dismiss")
    def dismiss(id:ID,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            if not c.execute("DELETE FROM workplans WHERE id=? AND owner=? AND confirmed=0",(id,user["id"])).rowcount:
                raise Fault(409,"План уже закрыт")
        return {"ok":True}

    @app.post("/api/software/{id}/decision")
    def decision(id:ID,b:Decision,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            expire(c,store.clock())
            row=c.execute("SELECT j.*,p.code FROM software_jobs j JOIN workplans p ON p.id=j.plan WHERE j.id=?",(id,)).fetchone()
            if not row or row["state"] not in ("waiting","manual","finished","unconfirmed","failed"):
                raise Fault(409,"Заявку уже нельзя изменить.")
            if row["code"].startswith("zip:") and b.decision=="verified":
                raise Fault(409,"Дождитесь отчёта агента.")
            if row["state"] in ("finished","unconfirmed") and b.decision=="cancelled":
                raise Fault(409,"Проверьте результат на ПК.")
            c.execute("UPDATE software_jobs SET state=?,changed=? WHERE id=?",(b.decision,store.clock(),id))
            store._log(c,"curator:"+user["id"],"software_result",row["device"],id+" / "+b.decision)
        return {"ok":True}

    @app.post("/api/agent/{id}/apps")
    def pending(id:Device,b:Body,token:str=Depends(agent_token)):
        with store.tx() as c:
            store.authorize(id,token)
            expire(c,store.clock())
            d=store._device(c,id)
            if not eligible(c,d,store):return {"items":[]}
            return {"items":[dict(r) for r in c.execute("""SELECT j.id,p.code FROM software_jobs j
                 JOIN workplans p ON p.id=j.plan WHERE j.device=? AND j.binding=? AND j.state='waiting'
                 ORDER BY j.changed LIMIT 10""",(id,d["token_hash"])) if not r["code"].startswith("zip:") and r["code"]!="manual" and supported(r["code"],d)]}

    @app.post("/api/agent/{id}/apps-result")
    def report(id:Device,b:Result,token:str=Depends(agent_token)):
        with store.tx() as c:
            store.authorize(id,token)
            expire(c,store.clock())
            d=store._device(c,id)
            row=c.execute("SELECT j.*,p.code FROM software_jobs j JOIN workplans p ON j.plan=p.id WHERE j.id=? AND j.device=? AND j.binding=?",(b.id,id,d["token_hash"])).fetchone()
            if not row or row["code"]=="manual" or not supported(row["code"],d):raise Fault(404,"Заявка не найдена")
            auto=row["code"] in EDITIONS
            if auto:
                if b.code!=row["code"] or b.status=="declined":raise Fault(409,"Пакет не совпадает")
                if b.status=="start" and not slot(c,store.clock()):raise Fault(409,"Дождитесь свободного места")
                if b.status=="publish":
                    if row["state"]!="running" or d["paused"] or store._loan(c,id):
                        raise Fault(409,"Публикация недоступна")
                    return {"ok":True}
                if (row["state"]==b.status and b.status!="start") or (row["state"]=="installed" and b.status=="finished"):return {"ok":True}
            elif b.status not in ("start","declined","finished","failed") or b.code is not None:
                raise Fault(409,"Для этой заявки нужен локальный администратор")
            if b.status in ("start","declined"):
                if row["state"]!="waiting" or not eligible(c,d,store) or (row["code"].startswith("upgrade-") and not supports_upgrade(d)):raise Fault(409,"Заявка недоступна")
            elif row["state"]!="running":raise Fault(409,"Установка ещё не началась или уже закрыта")
            state="running" if b.status=="start" else "installed" if auto and b.status=="finished" else b.status
            c.execute("UPDATE software_jobs SET state=?,changed=? WHERE id=?",(state,store.clock(),b.id))
            store._log(c,"agent","software_result",id,b.id+" / "+state)
        return {"ok":True}

