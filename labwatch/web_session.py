"""Per-tab sessions. The tab handle alone grants no access."""
import re, secrets
from fastapi import HTTPException
from .store import digest

def secure(request,surface):
    return request.url.scheme=="https" or (surface=="cloud" and request.url.hostname not in ("localhost","127.0.0.1"))

def cookie_name(request,surface,handle):
    return ("__Host-" if secure(request,surface) else "")+"lw-"+handle

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS web_sessions(
      hash TEXT PRIMARY KEY, owner TEXT NOT NULL, binding TEXT NOT NULL, touched REAL NOT NULL, expires REAL NOT NULL)""")
    for table in ("staff","pupils"):
        db.execute(f"""CREATE TRIGGER IF NOT EXISTS end_web_{table} AFTER UPDATE OF token_hash,active ON {table}
            WHEN OLD.token_hash<>NEW.token_hash OR NEW.active=0
            BEGIN DELETE FROM web_sessions WHERE owner=OLD.id; END""")

def issue(store,request,response,surface,identity):
    if request.headers.get("sec-fetch-site","same-origin")!="same-origin":raise HTTPException(403)
    auth=request.headers["authorization"]
    if not auth.startswith("Bearer "):raise HTTPException(403)
    source=digest(auth[7:])
    handle=secrets.token_hex(12)
    secret=secrets.token_urlsafe(32)
    owner=identity["id"]
    with store.tx() as c:
        now=store.clock()
        previous=c.execute("SELECT binding,expires FROM sessions WHERE hash=? AND owner=? AND expires>?",(source,owner,now)).fetchone()
        binding=previous["binding"] if previous else source
        expiry=previous["expires"] if previous else now+3600
        if not c.execute("SELECT 1 FROM people WHERE id=? AND token_hash=?",(owner,binding)).fetchone():
            if surface=="combined" and owner=="bootstrap":return {"local":True}
            raise HTTPException(401)
        if previous:c.execute("DELETE FROM sessions WHERE hash=?",(source,))
        c.execute("DELETE FROM web_sessions WHERE expires<=? OR touched<=?",(now,now-900))
        c.execute("INSERT INTO web_sessions VALUES(?,?,?,?,?)",(digest(handle+secret),owner,binding,now,expiry))
        c.execute("DELETE FROM web_sessions WHERE owner=? AND rowid NOT IN (SELECT rowid FROM web_sessions WHERE owner=? ORDER BY rowid DESC LIMIT 5)",(owner,owner))
    response.set_cookie(cookie_name(request,surface,handle),secret,path="/",httponly=True,
                        secure=secure(request,surface),samesite="strict",max_age=max(1,int(expiry-now)))
    return {"tab":handle}

def resolve(store,request,surface,handle):
    if not re.fullmatch("[a-f0-9]{24}",handle) or request.headers.get("sec-fetch-site","same-origin")!="same-origin":
        raise HTTPException(401)
    name=cookie_name(request,surface,handle)
    secret=request.cookies.get(name,"")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):raise HTTPException(401)
    h=digest(handle+secret)
    now=store.clock()
    with store.lock:
        row=store.db.execute("""SELECT id,role,binding,touched FROM web_sessions s JOIN people p
            ON p.id=s.owner AND p.token_hash=s.binding WHERE s.hash=? AND s.expires>? AND s.touched>?""",(h,now,now-900)).fetchone()
        if not row:raise HTTPException(401,"Сеанс завершён")
        if request.headers.get("x-lw-active")=="1" and now-row["touched"]>=15:
            with store.tx() as c:c.execute("UPDATE web_sessions SET touched=? WHERE hash=?",(now,h))
        request.state.web_auth=(h,name,row["binding"])
        return {"id":row["id"],"role":row["role"]}
