"""Staff API extensions. An agent can only redeem an expiring pairing code."""
from typing import Annotated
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
class PairCode(Body):
    code:str=Field(pattern=r"^LW-[A-Za-z0-9_-]{32}$")
class Credentials(Body):
    provider:str=Field(min_length=1,max_length=64)
    model:str=Field(max_length=200)
    key:SecretStr=Field(min_length=8,max_length=2048)
class Message(Body):
    text:str=Field(min_length=1,max_length=2400)
class Question(Body):
    text:str=Field(min_length=1,max_length=800)
    device_id:DeviceCode|None=None
    external:bool=Field(default=False,strict=True)
    history:list[Annotated[str,Field(min_length=1,max_length=800)]]=Field(default_factory=list,max_length=3)
class Member(Body):
    username:StaffCode

def installer_available(request,surface):
    return surface=="cloud" and request.url.hostname==ORIGIN.split("//")[1] and SETUP.is_file()

def routes(app,store,staff,admin,actor,settings,surface):
    @app.post("/api/enroll")
    def enroll(b:PairCode):
        return store.enroll(b.code)

    @app.post("/api/devices/{id}/pair")
    def pair(id:DeviceCode,b:PairOptions,user:Annotated[dict,Depends(admin)]):
        return store.begin_pair(id,actor(user),b.allow_repair)

    @app.post("/api/devices/{id}/pause")
    def pause(id:DeviceCode,b:Pause,user:Annotated[dict,Depends(admin)]):
        return store.pause(id,b.paused,actor(user))

    @app.post("/api/devices/{id}/diagnose")
    def diagnose(id:DeviceCode,user:Annotated[dict,Depends(staff)]):
        return store.request_diagnostics(id,actor(user))

    @app.post("/api/devices/{id}/detach")
    def detach(id:DeviceCode,user:Annotated[dict,Depends(admin)]):
        store.detach(id,actor(user))
        return {"ok":True}

    @app.post("/api/installer")
    def download(b:PairCode,request:Request,user:Annotated[dict,Depends(admin)]):
        if not installer_available(request,surface):
            raise Fault(409,"Установщик доступен на основном домене Railway.")
        store.check_pair(b.code)
        # Standard non-executable trailer: no scripts or admin/device/AI keys.
        # The installer copies only the base executable, discarding the code.
        return Response(SETUP.read_bytes()+TRAILER+b.code.encode("ascii"),
                        media_type="application/octet-stream",
                        headers={"Content-Disposition":'attachment; filename="LabWatch.exe"'})

    @app.get("/api/ai/providers")
    def providers(user:Annotated[dict,Depends(admin)]):
        return {"providers":public_models()}

    @app.post("/api/ai/configure")
    def configure(b:Credentials,user:Annotated[dict,Depends(admin)]):
        key=b.key.get_secret_value().strip()
        if store.is_internal_key(key) or key.startswith("LW-"):
            raise Fault(422,"Здесь нужен ключ провайдера ИИ. Ключи LabWatch не подходят.")
        return settings.change(actor(user),from_preset(b.provider,b.model,key))

    @app.post("/api/ai/check")
    def check(user:Annotated[dict,Depends(admin)]):
        return settings.change(actor(user))

    @app.post("/api/ai/disconnect")
    def disconnect(user:Annotated[dict,Depends(admin)]):
        return settings.change(actor(user),disable=True)

    @app.post("/api/assistant")
    def assistant(b:Question,user:Annotated[dict,Depends(staff)]):
        return assistant_reply(settings.advisor,store.snapshot(),b.device_id,b.text,b.external,b.history)

    @app.get("/api/team")
    def members(user:Annotated[dict,Depends(staff)]):
        return {"messages":store.messages(),"members":store.list_staff() if user["role"]=="admin" else []}

    @app.post("/api/team/messages")
    def message(b:Message,user:Annotated[dict,Depends(staff)]):
        return store.post_message(user["id"],clean_message(b.text))

    @app.post("/api/team/members")
    def add(b:Member,user:Annotated[dict,Depends(admin)]):
        if b.username.lower() in ("railway-admin","bootstrap","system","agent"):
            raise Fault(422,"Этот ID зарезервирован")
        return {"id":b.username,"key":store.issue_staff(b.username,"curator")}

    @app.post("/api/team/members/{id}/revoke")
    def revoke(id:StaffCode,user:Annotated[dict,Depends(admin)]):
        if not any(x["id"]==id and x["role"]=="curator" for x in store.list_staff()):
            raise Fault(403,"Из панели можно отзывать только доступ кураторов")
        store.revoke_staff(id)
        return {"ok":True}
