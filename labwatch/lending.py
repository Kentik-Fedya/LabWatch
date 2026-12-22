"""Authenticated self-service. The sticker identifies a device, never a user."""
import secrets
from typing import Annotated
from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field
from .errors import Fault

class Body(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)

class Scan(Body):
    code:str=Field(pattern=r"^[a-zA-Z0-9_-]{24}$")

class Loan(Body):
    loan_id:int=Field(strict=True,gt=0,le=9223372036854775807)

class Problem(Loan):
    text:str=Field(min_length=1,max_length=800)

def sticker(store,device):
    with store.tx() as c:
        store._device(c,device)
        row=c.execute("SELECT code FROM stickers WHERE device_id=?",(device,)).fetchone()
        if row:return row["code"]
        code=secrets.token_urlsafe(18)
        c.execute("INSERT INTO stickers VALUES (?,?)",(device,code))
        return code

def reports(store):
    with store.lock:
        return [dict(r) for r in store.db.execute("""
          SELECT r.id,r.text,r.created,l.device_id,l.borrower FROM pupil_reports r
          JOIN loans l ON l.id=r.loan_id WHERE r.closed IS NULL ORDER BY r.created DESC""")]

def routes(app,store,account,staff,actor):
    def student(user:Annotated[dict,Depends(account)]):
        if user["role"]!="student":raise Fault(403,"Войдите с ключом ученика")
        return user

    def own(c,b,u):
        row=c.execute("SELECT device_id FROM loans WHERE id=? AND borrower=? AND returned IS NULL",
                      (b.loan_id,u["id"])).fetchone()
        if not row:raise Fault(409,"Эта выдача уже недоступна. Обновите кабинет.")
        return row["device_id"]

    @app.post("/api/student/scan")
    def scan(b:Scan,user:Annotated[dict,Depends(student)]):
        with store.lock:
            row=store.db.execute("SELECT device_id FROM stickers WHERE code=?",(b.code,)).fetchone()
            if not row:raise Fault(404,"Метка недействительна. Обратитесь к куратору.")
            return {"device_id":row["device_id"]}

    @app.post("/api/student/take")
    def take(b:Scan,user:Annotated[dict,Depends(student)]):
        with store.tx() as c:
            store._expire(c)
            device=scan(b,user)["device_id"]
            if c.execute("SELECT 1 FROM loans WHERE borrower=? AND returned IS NULL",(user["id"],)).fetchone():
                raise Fault(409,"Сначала сдайте текущий ноутбук.")
            d=store._device(c,device)
            reason=store._readiness_reason(c,d)
            if reason or (d["kind"]=="real" and not d["token_hash"]):
                raise Fault(409,"Ноутбук недоступен. Выберите другой или обратитесь к куратору.")
            cur=c.execute("INSERT INTO loans(device_id,borrower,opened) VALUES(?,?,?)",(device,user["id"],store.clock()))
            store._log(c,actor(user),"checkout",device,"По QR")
            return {"loan_id":cur.lastrowid,"device_id":device}

    @app.post("/api/student/return")
    def give_back(b:Loan,user:Annotated[dict,Depends(student)]):
        with store.tx() as c:
            device=own(c,b,user)
            c.execute("UPDATE loans SET returned=? WHERE id=?",(store.clock(),b.loan_id))
            store._log(c,actor(user),"return",device,"Ученик отметил возврат")
            return {"ok":True}

    @app.post("/api/student/problem")
    def problem(b:Problem,user:Annotated[dict,Depends(student)]):
        with store.tx() as c:
            device=own(c,b,user)
            if c.execute("SELECT count(*) FROM pupil_reports WHERE loan_id=?",(b.loan_id,)).fetchone()[0]>=10:
                raise Fault(429,"Уже отправлено 10 сообщений. Обратитесь к куратору.")
            c.execute("INSERT INTO pupil_reports(loan_id,text,created) VALUES(?,?,?)",(b.loan_id,b.text,store.clock()))
            store._log(c,actor(user),"pupil_report",device,"Сообщение о проблеме")
            return {"ok":True}

    @app.post("/api/reports/{rid}/resolve")
    def resolve(rid:int,user:Annotated[dict,Depends(staff)]):
        if not 0<rid<=9223372036854775807:raise Fault(404,"Нет такого обращения")
        with store.tx() as c:
            r=c.execute("""SELECT l.device_id FROM pupil_reports r JOIN loans l ON l.id=r.loan_id
                         WHERE r.id=? AND r.closed IS NULL""",(rid,)).fetchone()
            if not r:raise Fault(404,"Обращение не найдено или уже закрыто")
            c.execute("UPDATE pupil_reports SET closed=? WHERE id=?",(store.clock(),rid))
            store._log(c,actor(user),"pupil_resolved",r["device_id"],str(rid))
            return {"ok":True}
