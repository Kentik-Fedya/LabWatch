"""Two human roles. Computer credentials never authenticate a human session."""
import json, secrets, uuid
from cryptography.fernet import InvalidToken
from .store import Fault, digest

def init(c):
    c.executescript("""
      CREATE TABLE IF NOT EXISTS pupils(id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, active INTEGER DEFAULT 1);
      CREATE TABLE IF NOT EXISTS view_only(hash TEXT PRIMARY KEY REFERENCES sessions(hash) ON DELETE CASCADE);
      CREATE TABLE IF NOT EXISTS titles(owner TEXT PRIMARY KEY,title TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS directors(owner TEXT PRIMARY KEY);
      CREATE TABLE IF NOT EXISTS profiles(owner TEXT PRIMARY KEY,display TEXT,salt BLOB,verifier BLOB,binding TEXT);
      CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY,owner TEXT,binding TEXT,expires REAL);
      CREATE TABLE IF NOT EXISTS login_attempt(login TEXT,at REAL);
      CREATE VIEW IF NOT EXISTS people AS SELECT id,'curator' AS role,token_hash FROM staff WHERE active=1
        UNION ALL SELECT id,'student',token_hash FROM pupils WHERE active=1;
      CREATE TABLE IF NOT EXISTS preferences(owner TEXT PRIMARY KEY, theme TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS conversations(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, updated REAL NOT NULL, contents BLOB NOT NULL
      );
      CREATE INDEX IF NOT EXISTS conversations_owner ON conversations(owner,updated DESC);
      -- Personal history cannot be read with a replacement credential. Keep
      -- the old encrypted rows out of all account scopes until normal expiry.
      CREATE TRIGGER IF NOT EXISTS retire_dialogs AFTER UPDATE OF token_hash,active ON staff
      WHEN OLD.token_hash<>NEW.token_hash OR NEW.active=0
      BEGIN
        UPDATE conversations SET owner='retired:'||lower(hex(randomblob(16))) WHERE owner=OLD.id;
      END;
    """)

def identity(store, token):
    with store.lock:
        row=store.db.execute("""
          SELECT id,'curator' AS role FROM staff WHERE active=1 AND token_hash=?
          UNION ALL SELECT id,'student' AS role FROM pupils WHERE active=1 AND token_hash=?
          """,(digest(token),)*2).fetchone()
        return dict(row) if row else None

def accounts(store):
    with store.lock:
        return [dict(r) for r in store.db.execute("""
          SELECT a.*,p.display,t.title FROM (SELECT id,CASE WHEN id IN (SELECT owner FROM directors) THEN 'director' ELSE 'curator' END AS role,active FROM staff
          UNION ALL SELECT id,'student' AS role,active FROM pupils WHERE active=1) a
          LEFT JOIN profiles p ON p.owner=a.id LEFT JOIN titles t ON t.owner=a.id ORDER BY role,id""")]

RESERVED={"bootstrap","railway-admin","system","agent","server-admin"}
def create_account(store, user, name, role, profile=None):
    if name.lower() in RESERVED or name.lower()==user["id"].lower():
        raise Fault(422,"Этот ID зарезервирован")
    key=secrets.token_urlsafe(36)
    with store.tx() as c:
        if c.execute("SELECT id FROM staff WHERE id=? COLLATE NOCASE UNION ALL SELECT id FROM pupils WHERE id=? COLLATE NOCASE",(name,name)).fetchone():
            raise Fault(409,"Этот ID уже занят. Для замены ключа выберите «Новый ключ».")
        if role=="student":
            c.execute("INSERT INTO pupils VALUES (?,?,1)",(name,digest(key)))
        elif role in ("curator","director"):
            if role=="director":
                if user["id"] not in ("railway-admin","bootstrap"):raise Fault(403,"Нужен владелец")
                c.execute("INSERT INTO directors VALUES (?)",(name,))
            c.execute("INSERT INTO staff VALUES (?,'curator',?,1)",(name,digest(key)))
        else:
            raise Fault(422,"Неизвестная роль")
        if profile:
            c.execute("INSERT INTO profiles VALUES (?,?,?,?,?)",(name,*profile,digest(key)))
        store._log(c,"curator:"+user["id"],"staff_issued",None,name+" / "+role)
    return {"id":name,"role":role} if profile else {"id":name,"role":role,"key":key}

def change_account(store,user,name,rotate):
    if name.lower() in RESERVED or name.lower()==user["id"].lower():
        raise Fault(403,"Нельзя сменить собственный или основной ключ из кабинета")
    key=secrets.token_urlsafe(36)
    with store.tx() as c:
        row=c.execute("SELECT 'curator' AS role FROM staff WHERE id=? UNION ALL SELECT 'student' FROM pupils WHERE id=?",(name,name)).fetchone()
        if not row:
            raise Fault(404,"Пользователь не найден")
        table="staff" if row["role"]=="curator" else "pupils"
        if c.execute("SELECT 1 FROM directors WHERE owner=?",(name,)).fetchone():
            if user["id"] not in ("railway-admin","bootstrap"):raise Fault(403,"Нужен владелец")
            row={"role":"director"}
        if rotate:
            c.execute(f"UPDATE {table} SET active=1,token_hash=? WHERE id=?",(digest(key),name))
        elif not c.execute(f"UPDATE {table} SET active=0 WHERE id=? AND active=1",(name,)).rowcount:
            raise Fault(409,"Доступ уже отозван")
        store._log(c,"curator:"+user["id"],"staff_issued" if rotate else "staff_revoked",None,name+" / "+row["role"])
        return {"id":name,"role":row["role"],"key":key} if rotate else {"ok":True}

def theme(store,user,value=None):
    if value:
        with store.tx() as c:
            c.execute("INSERT OR REPLACE INTO preferences VALUES (?,?)",(user["id"],value))
    with store.lock:
        r=store.db.execute("SELECT theme FROM preferences WHERE owner=?",(user["id"],)).fetchone()
        return r["theme"] if r else "blue"

def student_view(store,user):
    with store.lock:
        # Keep the query separate from fleet snapshots, even when the fleet is empty.
        return [dict(r) for r in store.db.execute("""
          SELECT id,device_id,opened FROM loans WHERE borrower=? AND returned IS NULL
          ORDER BY opened DESC""",(user["id"],))]

# Chat history is private to the curator and encrypted with the server's settings key.
# Only technical summaries and caller-supplied questions are passed to the model.
def _decode(settings,row,owner):
    if not settings.cipher:
        raise Fault(409,"Сохранение диалогов доступно на сервере")
    try:
        data=json.loads(settings.cipher.decrypt(bytes(row["contents"])))
        if data["owner"]!=owner or data["id"]!=row["id"]:
            raise ValueError()
        return data
    except (InvalidToken,ValueError,TypeError,KeyError):
        raise Fault(409,"Диалог недоступен после смены серверного ключа") from None

def get_thread(store,settings,owner,thread_id):
    with store.lock:
        row=store.db.execute("SELECT * FROM conversations WHERE owner=? AND id=? AND updated>?",(owner,thread_id,store.clock()-7*86400)).fetchone()
    if not row:raise Fault(404,"Диалог недоступен")
    return _decode(settings,row,owner)

def list_threads(store,settings,owner):
    with store.lock:
        rows=store.db.execute("SELECT * FROM conversations WHERE owner=? AND updated>? ORDER BY updated DESC LIMIT 20",(owner,store.clock()-7*86400)).fetchall()
    result=[]
    for row in rows:
        try:
            t=_decode(settings,row,owner)
            title=t["turns"][0]["q"][:64]
            device=t["device"]
        except Fault:
            title="История недоступна";device=None
        result.append({"id":row["id"],"updated":row["updated"],"title":title,"device":device})
    return result

def add_turn(store,settings,owner,thread,device,q,reply,*,credential):
    if not settings.cipher:return None
    data=thread or {"owner":owner,"id":uuid.uuid4().hex,"device":device,"turns":[],"revision":0}
    original=data["revision"]
    data["revision"]+=1
    turn={"q":q[:3500],**reply}
    if isinstance(turn.get("text"),str):turn["text"]=turn["text"][:12000]
    data["turns"]=(data["turns"]+[turn])[-30:]
    encrypted=settings.cipher.encrypt(json.dumps(data,ensure_ascii=False).encode())
    with store.tx() as c:
        if not c.execute("SELECT 1 FROM staff WHERE id=? AND token_hash=? AND active=1",
                         (owner,credential)).fetchone():
            raise Fault(401,"Личный ключ изменился. Войдите заново.")
        if thread:
            row=c.execute("SELECT * FROM conversations WHERE owner=? AND id=?",(owner,data["id"])).fetchone()
            if not row or _decode(settings,row,owner)["revision"]!=original:
                raise Fault(409,"Диалог изменён в другой вкладке. Откройте его заново.")
            c.execute("UPDATE conversations SET updated=?,contents=? WHERE id=? AND owner=?",(store.clock(),encrypted,data["id"],owner))
        else:
            c.execute("INSERT INTO conversations VALUES (?,?,?,?)",(data["id"],owner,store.clock(),encrypted))
        c.execute("DELETE FROM conversations WHERE owner=? AND id NOT IN (SELECT id FROM conversations WHERE owner=? ORDER BY updated DESC LIMIT 20)",(owner,owner))
    return data["id"]

def switch_role(store,user,uid,role,title=""):
    if user["id"] not in ("railway-admin","bootstrap") or uid.lower() in RESERVED:
        raise Fault(403,"Роль меняет владелец только для других пользователей")
    if role not in ("student","curator","director"):raise Fault(422,"Неизвестная роль")
    with store.tx() as c:
        row=c.execute("SELECT * FROM people WHERE id=?",(uid,)).fetchone()
        if not row:raise Fault(404,"Активный аккаунт не найден")
        old="director" if c.execute("SELECT 1 FROM directors WHERE owner=?",(uid,)).fetchone() else row["role"]
        if old==role:return {"role":role}
        if c.execute("SELECT 1 FROM loans WHERE borrower=? AND returned IS NULL",(uid,)).fetchone():
            raise Fault(409,"Сначала верните ноутбук")
        # Never turn an old student API key or session into an elevated credential.
        key=secrets.token_urlsafe(36)
        binding=digest(key)
        password=c.execute("UPDATE profiles SET binding=? WHERE owner=? AND binding=? AND verifier IS NOT NULL",
                           (binding,uid,row["token_hash"])).rowcount
        c.execute("DELETE FROM sessions WHERE owner=?",(uid,))
        c.execute("DELETE FROM directors WHERE owner=?",(uid,))
        c.execute("DELETE FROM titles WHERE owner=?",(uid,))
        if title:c.execute("INSERT INTO titles VALUES(?,?)",(uid,title))
        if row["role"]=="curator":
            c.execute("UPDATE staff SET active=0 WHERE id=?",(uid,))
            c.execute("DELETE FROM staff WHERE id=?",(uid,))
        else:c.execute("DELETE FROM pupils WHERE id=?",(uid,))
        if role=="student":c.execute("INSERT INTO pupils VALUES (?,?,1)",(uid,binding))
        else:
            c.execute("INSERT INTO staff VALUES (?,'curator',?,1)",(uid,binding))
            if role=="director":c.execute("INSERT INTO directors VALUES (?)",(uid,))
        store._log(c,"curator:"+user["id"],"role_changed",None,uid+" / "+old+" / "+role)
        result={"id":uid,"role":role}
        if not password:result["key"]=key
        return result

def summary(snapshot):
    rooms={}
    for d in snapshot["devices"]:
        r=rooms.setdefault(d["room"],dict(total=0,ready=0,issued=0))
        r["total"]+=1
        r["ready"]+=int(d["state"]=="ready")
        r["issued"]+=int(d["issued"])
    return {"counts":snapshot["counts"],"rooms":rooms,
            "issues":[{k:i[k] for k in ("room","device_id","title")} for i in snapshot["incidents"] if i["resolved"] is None]}
