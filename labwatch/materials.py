"""Distribute lesson handouts. No executable formats, URLs, user paths or launch actions."""
import base64
import hashlib
import json
import re
import uuid
from typing import Annotated, Literal

from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field

from .errors import Fault
from .software import Device, ID, select_targets

MAX_BYTES = 5 * 1024**2
CHUNK = 36864
SEGMENT = re.compile(r"[A-Za-zА-Яа-яЁё0-9_][A-Za-zА-Яа-яЁё0-9_ .()\-]{0,71}")
MAGIC = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff", "jpeg": b"\xff\xd8\xff", "pdf": b"%PDF-"}


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS lessons(
      id TEXT PRIMARY KEY, owner TEXT NOT NULL, credential TEXT NOT NULL,
      folder TEXT NOT NULL, files TEXT NOT NULL, expires REAL NOT NULL, approved INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS handouts(
      lesson TEXT REFERENCES lessons(id) ON DELETE CASCADE, idx INTEGER, data BLOB NOT NULL,
      PRIMARY KEY(lesson,idx));
    CREATE TABLE IF NOT EXISTS deliveries(
      lesson TEXT REFERENCES lessons(id) ON DELETE CASCADE, device TEXT NOT NULL,
      binding TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'waiting', PRIMARY KEY(lesson,device));
    CREATE INDEX IF NOT EXISTS lesson_device ON deliveries(device,state);
    CREATE TRIGGER IF NOT EXISTS expire_lessons AFTER UPDATE OF token_hash,active ON staff
    WHEN OLD.token_hash<>NEW.token_hash OR NEW.active=0
    BEGIN DELETE FROM lessons WHERE owner=OLD.id; END;
    CREATE TRIGGER IF NOT EXISTS detach_lessons AFTER UPDATE OF token_hash ON devices
    WHEN OLD.token_hash IS NOT NEW.token_hash
    BEGIN UPDATE deliveries SET state='detached' WHERE device=OLD.id AND state='waiting'; END;
    """)


def clean(c, now):
    c.execute("DELETE FROM lessons WHERE expires<=?", (now,))
    c.execute("""DELETE FROM handouts WHERE NOT EXISTS(
        SELECT 1 FROM deliveries WHERE lesson=handouts.lesson AND state='waiting')""")


def pending(c, d, now):
    row = c.execute("""SELECT l.id FROM deliveries t JOIN lessons l ON l.id=t.lesson
      WHERE t.device=? AND t.binding=? AND t.state='waiting' AND l.approved=1 AND l.expires>?
      ORDER BY l.expires LIMIT 1""", (d["id"], d["token_hash"], now)).fetchone()
    return row[0] if row else None


def valid(name):
    return (SEGMENT.fullmatch(name) and not name.endswith((" ", ".")) and ".." not in name
            and not re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", name.split(".")[0].strip(), re.I))


def decode(item):
    ext = item.name.lower().rsplit(".", 1)
    if len(ext)!=2 or not valid(item.name):
        raise Fault(422, "Проверьте имя файла.")
    try:
        data = base64.b64decode(item.data, validate=True)
        if data and ext[1]=="txt" and b"\0" not in data:
            data.decode("utf-8")
            return data
        if ext[1] in MAGIC and data.startswith(MAGIC[ext[1]]):
            return data
    except (ValueError, UnicodeError):
        pass
    raise Fault(422, "Поддерживаются PDF, PNG, JPEG и текст UTF-8.")


class Body(BaseModel):
    model_config=ConfigDict(extra="forbid")


class Handout(Body):
    name: str = Field(min_length=1, max_length=72)
    data: str = Field(min_length=1, max_length=7_000_000)


class Draft(Body):
    folder: str = Field(min_length=1, max_length=60)
    target: str = Field(min_length=1, max_length=500)
    files: list[Handout] = Field(max_length=10)


class Pull(Body):
    lesson: ID
    index: int = Field(default=-1, ge=-1, le=9)
    offset: int = Field(default=0, ge=0, le=MAX_BYTES)
    result: Literal["saved","conflict","failed"] | None = None


def capable(d):
    from .store import version_tuple
    return (d["kind"]=="real" and d["token_hash"] and not d["paused"]
            and version_tuple(d["agent_version"]) >= (0,9,1))


def routes(app, store, staff, agent_token):
    @app.post("/api/materials")
    def preview(b:Draft, user:Annotated[dict,Depends(staff)]):
        if not valid(b.folder) or len({f.name.casefold() for f in b.files})!=len(b.files):
            raise Fault(422,"Проверьте имя папки и уберите повторяющиеся имена файлов.")
        blobs=[decode(f) for f in b.files]
        size=sum(map(len,blobs))
        if size>MAX_BYTES:
            raise Fault(413,"До 5 МБ на одну отправку.")
        files=[dict(name=f.name,size=len(data),sha256=hashlib.sha256(data).hexdigest())
               for f,data in zip(b.files,blobs)]
        with store.tx() as c:
            now=store.clock()
            clean(c,now)
            group=select_targets(c,b.target.strip().casefold())
            targets=[d for d in group if capable(d)]
            if not targets:
                raise Fault(409,"Нет доступных агентов 0.9.1 или новее. Проверьте версию и паузу.")
            if (c.execute("SELECT COUNT(*) FROM lessons WHERE owner=?", (user["id"],)).fetchone()[0]>=40
                or c.execute("SELECT COALESCE(SUM(length(data)),0) FROM handouts").fetchone()[0]+size>64*1024**2):
                raise Fault(429,"Очередь заполнена. Дождитесь доставки.")
            lid=uuid.uuid4().hex
            c.execute("INSERT INTO lessons VALUES(?,?,?,?,?,?,0)",
                      (lid,user["id"],user["credential"],b.folder,json.dumps(files),now+300))
            c.executemany("INSERT INTO handouts VALUES (?,?,?)",((lid,i,data) for i,data in enumerate(blobs)))
            c.executemany("INSERT INTO deliveries(lesson,device,binding) VALUES(?,?,?)",
                          ((lid,d["id"],d["token_hash"]) for d in targets))
            return dict(id=lid,folder=b.folder,files=files,targets=[d["id"] for d in targets],
                        excluded=[d["id"] for d in group if not capable(d)],expires=now+300)

    @app.post("/api/materials/{id}/confirm")
    def confirm(id:ID,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            now=store.clock()
            if not c.execute("""UPDATE lessons SET approved=1,expires=? WHERE id=? AND owner=?
               AND credential=? AND approved=0 AND expires>?""",
               (now+86400,id,user["id"],user["credential"],now)).rowcount:
                raise Fault(409,"Подтверждение истекло или уже использовано.")
            rows=c.execute("SELECT * FROM deliveries WHERE lesson=?",(id,)).fetchall()
            for r in rows:
                d=store._device(c,r["device"])
                if not capable(d) or r["state"]!="waiting" or r["binding"]!=d["token_hash"]:
                    raise Fault(409,"Список ПК изменился. Подготовьте отправку ещё раз.")
            store._log(c,"curator:"+user["id"],"materials_approved",None,id+" / "+str(len(rows)))
            return {"count":len(rows)}

    @app.post("/api/materials/{id}/cancel")
    def cancel(id:ID,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            if not c.execute("DELETE FROM lessons WHERE id=? AND owner=? AND credential=? AND approved=0",
                             (id,user["id"],user["credential"])).rowcount:
                raise Fault(409,"План уже закрыт.")
            return {"ok":True}

    @app.get("/api/materials")
    def status(user:Annotated[dict,Depends(staff)]):
        return {"items":records(store,user)}

    @app.post("/api/agent/{id}/materials")
    def pull(id:Device,b:Pull,token:str=Depends(agent_token)):
        with store.tx() as c:
            store.authorize(id,token)
            d=store._device(c,id)
            if not capable(d) or pending(c,d,store.clock())!=b.lesson:
                raise Fault(409,"Материалы недоступны.")
            if b.result:
                c.execute("UPDATE deliveries SET state=? WHERE lesson=? AND device=?",(b.result,b.lesson,id))
                store._log(c,"agent","materials_result",id,b.lesson+" / "+b.result)
                clean(c,store.clock())
                return {"ok":True}
            if b.index<0:
                row=c.execute("SELECT folder,files FROM lessons WHERE id=?",(b.lesson,)).fetchone()
                return {"folder":row["folder"],"files":json.loads(row["files"])}
            part=c.execute("SELECT substr(data,?,?) FROM handouts WHERE lesson=? AND idx=?",
                           (b.offset+1,CHUNK,b.lesson,b.index)).fetchone()
            if not part or not part[0]:raise Fault(404,"Фрагмент недоступен.")
            return {"data":base64.b64encode(part[0]).decode("ascii")}

def records(store,user):
    with store.lock:
        return [dict(row) for row in store.db.execute("""
         SELECT l.id,l.folder,t.state,t.device FROM lessons l JOIN deliveries t ON t.lesson=l.id
         WHERE l.owner=? AND l.credential=? AND l.approved=1 AND l.expires>?
         ORDER BY l.expires DESC,t.device""",(user["id"],user["credential"],store.clock()))]
