"""Staff API extensions. An agent can only redeem an expiring pairing code."""
import re, secrets
from . import accounts
from typing import Annotated, Literal
from . import portal,software,__version__
from pathlib import Path
from fastapi import Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from .assistant import public_models, from_preset, clean_message, assistant_reply
from .store import Fault

SETUP=Path(__file__).parent.parent/"LabWatch.exe"
ORIGIN="https://labwatch-production.up.railway.app"
TRAILER=b"\nLABWATCH-PAIR-V1:"
DeviceCode=Annotated[str,Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,31}$")]
StaffCode=Annotated[str,Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")]
class Body(BaseModel):
    model_config=ConfigDict(extra="forbid")
class Pause(Body):
    paused:bool=Field(strict=True)
class PairOptions(Body):
    allow_repair:bool=Field(default=False,strict=True)
class DeviceEdit(Body):
    label:str=Field(min_length=1,max_length=60)
    room:str=Field(min_length=1,max_length=80)
class CommandBody(Body):
    text:str=Field(min_length=1,max_length=4000)
CommandID=Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]
class PairCode(Body):
    code:str=Field(pattern=r"^LW-[A-Za-z0-9_-]{32}$")
ThreadID=Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]
class Credentials(Body):
    provider:str=Field(min_length=1,max_length=64)
    model:str=Field(max_length=200)
    key:SecretStr|None=Field(default=None,min_length=8,max_length=2048)
    operators:list[Annotated[str,Field(max_length=200)]]|None=Field(default=None,max_length=2)
class Question(Body):
    checked_at:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    text:str=Field(min_length=1,max_length=3500)
    device_id:DeviceCode|None=None
    external:bool=Field(default=False,strict=True)
    advisers:Literal["main","first","second","all"]="main"
    thread_id:ThreadID|None=None
    remember:bool=Field(default=False,strict=True)
    history:list[Annotated[str,Field(min_length=1,max_length=3500)]]=Field(default_factory=list,max_length=6)
class Login(Body):
    username:StaffCode
    password:SecretStr=Field(min_length=1,max_length=128)
class Profile(Body):
    display:str=Field(min_length=1,max_length=60)
class Member(Body):
    display:str|None=Field(default=None,max_length=60)
    password:SecretStr|None=Field(default=None,min_length=10,max_length=128)
    username:StaffCode
    role:Literal["curator","student"]
class RoleChange(Body):
    role:Literal["curator","student"]
class Limit(Body):
    cap:int=Field(ge=0,le=5000,strict=True)
class Theme(Body):
    theme:Literal["light","dark"]

def installer_available(request,surface):
    return surface=="cloud" and request.url.hostname==ORIGIN.split("//")[1] and SETUP.is_file()

def routes(app,store,staff,account,actor,settings,surface):
    @app.post("/api/enroll")
    def enroll(b:PairCode):
        return store.enroll(b.code)

    @app.post("/api/devices/{id}/pair")
    def pair(id:DeviceCode,b:PairOptions,user:Annotated[dict,Depends(staff)]):
        return store.begin_pair(id,actor(user),b.allow_repair)

    @app.post("/api/devices/{id}/edit")
    def edit_device(id:DeviceCode,b:DeviceEdit,user:Annotated[dict,Depends(staff)]):
        if not b.label.strip() or not b.room.strip():
            raise Fault(422,"Название и кабинет не могут быть пустыми")
        return store.edit_device(id,b.label,b.room,actor(user))

    @app.post("/api/devices/{id}/pause")
    def pause(id:DeviceCode,b:Pause,user:Annotated[dict,Depends(staff)]):
        return store.pause(id,b.paused,actor(user))

    @app.post("/api/devices/{id}/diagnose")
    def diagnose(id:DeviceCode,user:Annotated[dict,Depends(staff)]):
        return store.request_diagnostics(id,actor(user))

    @app.post("/api/devices/{id}/command")
    def command(id:DeviceCode,b:CommandBody,user:Annotated[dict,Depends(staff)]):
        return store.queue_command(id,b.text,actor(user))

    @app.get("/api/devices/{id}/commands")
    def commands(id:DeviceCode,user:Annotated[dict,Depends(staff)]):
        return {"commands":store.commands(id)}

    @app.post("/api/commands/{id}/cancel")
    def cancel_command(id:CommandID,user:Annotated[dict,Depends(staff)]):
        return store.cancel_command(id,actor(user))

    @app.post("/api/devices/{id}/detach")
    def detach(id:DeviceCode,user:Annotated[dict,Depends(staff)]):
        store.detach(id,actor(user))
        return {"ok":True}

    @app.post("/api/devices/{id}/remove")
    def remove_device(id:DeviceCode,user:Annotated[dict,Depends(staff)]):
        store.detach(id,actor(user),remove=True)
        return {"ok":True}

    @app.post("/api/installer")
    def download(b:PairCode,request:Request,user:Annotated[dict,Depends(staff)]):
        if not installer_available(request,surface):
            raise Fault(409,"Установщик доступен на основном домене Railway.")
        store.check_pair(b.code)
        # Standard non-executable trailer: no scripts or admin/device/AI keys.
        # The installer copies only the base executable, discarding the code.
        return Response(SETUP.read_bytes()+TRAILER+b.code.encode("ascii"),
                        media_type="application/octet-stream",
                        headers={"Content-Disposition":f'attachment; filename="LabWatch-{__version__}.exe"' })

    @app.get("/api/ai/providers")
    def providers(user:Annotated[dict,Depends(staff)]):
        return {"providers":public_models()}

    @app.post("/api/ai/configure")
    def configure(b:Credentials,user:Annotated[dict,Depends(staff)]):
        if b.key is None:
            current=settings.advisor.config
            if not current or current.provider!=b.provider:
                raise Fault(422,"Укажите ключ выбранного провайдера")
            key=current.api_key
        else:key=b.key.get_secret_value().strip()
        if store.is_internal_key(key) or key.startswith("LW-"):
            raise Fault(422,"Здесь нужен ключ провайдера ИИ. Ключи LabWatch не подходят.")
        return settings.change(actor(user),from_preset(b.provider,b.model,key),operators=b.operators)

    @app.post("/api/ai/budget")
    def budget(b:Limit,user:Annotated[dict,Depends(staff)]):
        if not settings.cipher:raise Fault(403,"Нужна облачная панель")
        return settings.budget.change(b.cap,actor(user))

    @app.post("/api/ai/check")
    def check(user:Annotated[dict,Depends(staff)]):
        return settings.change(actor(user))

    @app.post("/api/ai/disconnect")
    def disconnect(user:Annotated[dict,Depends(staff)]):
        return settings.change(actor(user),disable=True)

    @app.post("/api/assistant")
    def assistant(b:Question,user:Annotated[dict,Depends(staff)]):
        q=clean_message(b.text)
        owner=user["id"]
        thread=portal.get_thread(store,settings,owner,b.thread_id) if b.thread_id else None
        if thread and thread["device"]!=b.device_id:
            raise Fault(409,"При смене ПК начните новый диалог")
        window=thread["turns"][-12:] if thread else []
        recent=window
        previous=[t for t in window if t.get("ai")][-4:]
        # Built-in command results in this thread are passed as facts so the
        # model can explain them without inventing new outcomes.
        actions=[t for t in recent if not t.get("ai") and t.get("source") in
                 ("Диагностика","Групповая проверка","План установки","Правила LabWatch")]
        history=[t["q"] for t in previous] if thread else b.history
        roster=settings.operators
        chosen={"main":[],"first":roster[:1],"second":roster[1:2],"all":roster}[b.advisers]
        if b.external and b.advisers!="main" and not chosen:
            raise Fault(409,"Эта модель не подключена. Обновите список в настройках.")
        answers=[t["text"] for t in previous]
        command=re.fullmatch(r"(?i)(проверь|проверить|покажи ошибки|статус|/check|/status)(?:\s+([a-z0-9][a-z0-9_-]{0,31}))?\s*[.!?]?",q)
        lookup=re.fullmatch(r"(?i)(?:луч,?\s+)?(?:найди|поищи|найти|поиск)\s+(?:(?:программу|приложение|пакет)\s+)?(.{1,60})",q)
        plan=software.preview(store,owner,q,b.device_id)
        group=re.fullmatch(r"(?i)(?:проверь|проверить|/check)\s+(?:все(?:\s+(?:пк|ноутбуки|компьютеры|устройства))?|кабинет\s+([\w .-]{1,80}?))\s*[.!?]?",q)
        fix=re.fullmatch(r"(?i)(?:почини|исправь|восстанови)(?: кеш| кэш| ошибки)?(?: на)?(?: ([a-z0-9][a-z0-9_-]{0,31}))?[.!?]?",q)
        if fix:
            device=(fix.group(1) or b.device_id or "").upper()
            if not device or (b.device_id and b.device_id!=device):raise Fault(409,"Укажите один ноутбук для проверки.")
            reply=assistant_reply(settings.advisor,store.snapshot(),device,q,False,[])
            reply["device"]=device
            reply["text"]+="\nИзменений нет. Доступное восстановление требует вашего подтверждения."
        elif group:
            if b.device_id:
                raise Fault(409,"Для групповой проверки выберите «Все ПК» над сообщениями.")
            batch=store.check_group(actor(user),group.group(1))
            report=[f"Проверка запрошена для {len(batch['targets'])} ПК." if batch["targets"] else "Сейчас нет доступных ПК для новой проверки."]
            if batch["skipped"]:
                report.append("Пропущены "+", ".join(batch["skipped"])+". Нет свежей связи, агент на паузе или недавно уже запрашивали проверку.")
            reply={"text":"\n".join(report),"source":"Групповая проверка","ai":False,"batch":batch}
        elif command:
            target=(command.group(2) or b.device_id or "").upper()
            if not target:raise Fault(422,"Укажите ID или выберите устройство над сообщениями.")
            if b.device_id and b.device_id!=target:
                raise Fault(409,"В чате выбран другой ПК. Смените устройство перед запросом.")
            if command.group(1).lower() in ("проверь","проверить","/check"):
                check=store.request_diagnostics(target,actor(user))
                reply={"text":"Запрос передан. Жду свежий замер и проверку журнала Windows.","source":"Диагностика","ai":False,"check":target,"requested":check["expires"]-60}
            else:
                reply=assistant_reply(settings.advisor,store.snapshot(),target,q,False,[],recent_commands=store.commands(target,limit=3))
                reply["device"]=target
        elif lookup:
            query=lookup.group(1).strip(' «»"?!')
            exact,ids=software.catalog.find(query)
            edition=software.EDITIONS.get(software.BY_TITLE.get(query.casefold()))
            lines=[]
            if edition:lines.append("LabWatch — "+edition["title"]+" "+edition["version"]+". Достаточно подтверждения в чате.")
            if ids:lines.append("WinGet — "+", ".join(ids)+". Нужен администратор на ПК.")
            reply={"text":"\n".join(lines) if lines else "В каталогах нет совпадений. Проверьте название или ID.","source":"Поиск программ","ai":False}
        elif plan:
            reply={"text":("Проверю архив и разверну программу в папке LabWatch Apps. Подтверждение на ПК не потребуется." if plan["automatic"] else
                           "Для установки одним нажатием нужен агент версии 0.9.2 или 0.9.3. Сейчас потребуется администратор на ПК." if plan["needs_update"] else
                           "Для этой программы нужен агент 0.9.0. На старых ПК доступна только ручная установка." if plan["manual"] else
                           "Для установки через WinGet понадобится подтверждение администратора на самом ПК."),
                   "source":"План установки","ai":False,"plan":plan}
        elif re.fullmatch(r"(?i)(?:сколько (?:устройств|пк|ноутбуков)|какие (?:пк|ноутбуки) готовы(?: к выдаче)?|сводка|готовность)[?.!]?",q):
            reply=assistant_reply(settings.advisor,store.snapshot(),b.device_id,q,False,[])
        else:
            recent_commands=store.commands(b.device_id,limit=3) if b.device_id else ()
            snapshot=store.snapshot()
            if b.checked_at is not None:
                device=next((d for d in snapshot["devices"] if d["id"]==b.device_id),None)
                if not device or not device["fresh"] or device["checking"] or device["checked_at"]!=b.checked_at or abs(snapshot["now"]-b.checked_at)>60:
                    raise Fault(409,"Нужна новая проверка ПК")
                # Only typed measurements for an automatic analysis. Exclude free text from the agent.
                device["software"]=device["windows_version"]=None
                history,answers,actions,recent_commands=[],[],[],[]
            advisor=settings.advisor
            reply=assistant_reply(advisor,snapshot,b.device_id,q,b.external,history,chosen,answers,actions,recent_commands)
            settings.record_response(advisor,reply)
        if b.remember or thread:
            reply["thread_id"]=portal.add_turn(store,settings,owner,thread,b.device_id,q,reply,credential=user["credential"])
        return reply

    @app.get("/api/dialogs")
    def dialogs(user:Annotated[dict,Depends(staff)]):
        return {"dialogs":portal.list_threads(store,settings,user["id"])}

    @app.get("/api/dialogs/{id}")
    def dialog(id:ThreadID,user:Annotated[dict,Depends(staff)]):
        data=portal.get_thread(store,settings,user["id"],id)
        with store.lock:
            for turn in data["turns"]:
                if turn.get("plan"):
                    row=store.db.execute("SELECT confirmed FROM workplans WHERE id=? AND owner=?",
                        (turn["plan"]["id"],user["id"])).fetchone()
                    turn["confirmed"]=bool(row and row[0])
                    turn["closed"]=not row
        return data

    @app.post("/api/dialogs/{id}/delete")
    def delete_dialog(id:ThreadID,user:Annotated[dict,Depends(staff)]):
        with store.tx() as c:
            if not c.execute("DELETE FROM conversations WHERE owner=? AND id=?",(user["id"],id)).rowcount:
                raise Fault(404,"Диалог недоступен")
        return {"ok":True}

    @app.post("/api/preferences")
    def preferences(b:Theme,user:Annotated[dict,Depends(account)]):
        return {"theme":portal.theme(store,user,b.theme)}

    @app.post("/api/login")
    def login(request:Request,b:Login):
        from .login_guard import source
        return accounts.login(store,b.username,b.password.get_secret_value(),source(request,surface))

    @app.post("/api/logout")
    def logout(request:Request,response:Response,user:Annotated[dict,Depends(account)]):
        from .store import digest
        with store.tx() as c:
            if hasattr(request.state,"web_auth"):
                from .web_session import secure
                h,name,_=request.state.web_auth
                c.execute("DELETE FROM web_sessions WHERE hash=?",(h,))
                response.delete_cookie(name,secure=secure(request,surface),httponly=True,samesite="strict")
            else:c.execute("DELETE FROM sessions WHERE hash=?",(digest(request.headers["authorization"][7:]),))
        return {"ok":True}

    @app.post("/api/profile")
    def profile(b:Profile,user:Annotated[dict,Depends(staff)]):
        display=accounts.name(b.display)
        with store.tx() as c:
            c.execute("INSERT INTO profiles(owner,display) VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET display=excluded.display",(user["id"],display))
        return {"display":display}

    @app.get("/api/accounts")
    def members(user:Annotated[dict,Depends(staff)]):
        return {"members":portal.accounts(store)}

    @app.post("/api/accounts")
    def add(b:Member,user:Annotated[dict,Depends(staff)]):
        profile=None
        if b.password is not None or b.display is not None:
            if not b.password or not b.password.get_secret_value().strip() or not b.display:
                raise Fault(422,"Укажите имя и пароль")
            salt=secrets.token_bytes(16)
            profile=(accounts.name(b.display),salt,accounts.password_hash(b.password.get_secret_value(),salt))
        return portal.create_account(store,user,b.username,b.role,profile)

    @app.post("/api/accounts/{id}/role")
    def change_role(id:StaffCode,b:RoleChange,user:Annotated[dict,Depends(staff)]):
        return portal.switch_role(store,user,id,b.role)

    @app.post("/api/accounts/{id}/revoke")
    def revoke(id:StaffCode,user:Annotated[dict,Depends(staff)]):
        return portal.change_account(store,user,id,False)

    @app.post("/api/accounts/{id}/rotate")
    def rotate(id:StaffCode,user:Annotated[dict,Depends(staff)]):
        return portal.change_account(store,user,id,True)
