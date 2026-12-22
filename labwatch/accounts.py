"""Login sessions are bound to a specific credential generation, never a role from the client."""
import hashlib, secrets, threading
from .store import digest, Fault

slots=threading.BoundedSemaphore(2)

def password_hash(password,salt):
    if not slots.acquire(False):
        raise Fault(429,"Повторите вход через несколько секунд")
    try:
        return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=67108864)
    finally:
        slots.release()

def name(value):
    clean=" ".join(value.split())
    if not clean or any(not x.isprintable() or x in "<>" for x in clean):
        raise Fault(422,"Проверьте имя")
    return clean

def login(store,username,password):
    now=store.clock()
    with store.tx() as c:
        c.execute("DELETE FROM login_attempt WHERE at<=?",(now-60,))
        if c.execute("SELECT COUNT(*) FROM login_attempt").fetchone()[0]>=120 or c.execute(
            "SELECT COUNT(*) FROM login_attempt WHERE login=?",(username.lower(),)).fetchone()[0]>=6:
            raise Fault(429,"Слишком много попыток. Подождите минуту.")
        ticket=c.execute("INSERT INTO login_attempt VALUES (?,?)",(username.lower(),now)).lastrowid
        row=c.execute("SELECT * FROM profiles WHERE owner=? COLLATE NOCASE AND salt IS NOT NULL",(username,)).fetchone()
    result=password_hash(password,row["salt"] if row else secrets.token_bytes(16))
    if not row or not secrets.compare_digest(result,row["verifier"]):
        raise Fault(401,"Неверный логин или пароль")
    key=secrets.token_urlsafe(36)
    with store.tx() as c:
        if not c.execute("SELECT 1 FROM people WHERE id=? AND token_hash=?",(row["owner"],row["binding"])).fetchone():
            raise Fault(401,"Неверный логин или пароль")
        c.execute("DELETE FROM login_attempt WHERE rowid=?",(ticket,))
        c.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        c.execute("INSERT INTO sessions VALUES (?,?,?,?)",(digest(key),row["owner"],row["binding"],now+3600))
        c.execute("DELETE FROM sessions WHERE owner=? AND rowid NOT IN (SELECT rowid FROM sessions WHERE owner=? ORDER BY rowid DESC LIMIT 5)",(row["owner"],)*2)
    return {"session":key}

def retire_students(store,cutoff):
    if not 0<cutoff<=store.clock():raise ValueError("Invalid cutoff")
    marker="students:"+str(cutoff)
    with store.tx() as c:
        if c.execute("SELECT 1 FROM fleet_operations WHERE marker=?",(marker,)).fetchone():return
        removed=skipped=0
        for row in c.execute("SELECT id FROM pupils WHERE active=1").fetchall():
            uid=row["id"]
            if c.execute("SELECT 1 FROM loans WHERE borrower=? AND returned IS NULL",(uid,)).fetchone() or c.execute(
                "SELECT 1 FROM audit WHERE event='staff_issued' AND at>? AND detail=?",(cutoff,uid+" / student")).fetchone():
                skipped+=1
                continue
            c.execute("UPDATE pupils SET active=0,token_hash=? WHERE id=?",(digest(secrets.token_urlsafe(36)),uid))
            c.execute("DELETE FROM preferences WHERE owner=?",(uid,))
            c.execute("DELETE FROM profiles WHERE owner=?",(uid,))
            c.execute("DELETE FROM sessions WHERE owner=?",(uid,))
            store._log(c,"server-admin","staff_revoked",None,uid+" / student")
            removed+=1
        c.execute("INSERT INTO fleet_operations VALUES (?,?,?,?)",(marker,store.clock(),removed,skipped))
        return removed,skipped,c.execute("SELECT COUNT(*) FROM pupils WHERE active=1").fetchone()[0],c.execute("SELECT COUNT(*) FROM staff WHERE active=1").fetchone()[0]
