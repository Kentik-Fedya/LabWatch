import asyncio, contextlib, hmac, re
from pathlib import Path
from typing import Annotated, Literal
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Header, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field, ConfigDict, model_validator
from .store import Store, Fault, digest
from . import portal,software,lending,panel,login_guard,materials,web_session
from .assistant import ModelSettings
from .panel import routes,installer_available
from fastapi.exceptions import RequestValidationError
from . import __version__

def body_limit(path):
 if path=="/api/materials":return 7_100_000
 if path=="/api/assistant":return 131072
 return 16384

class BoundedBody:
 """Reject oversized/chunked request bodies before buffering them in framework parsing."""
 def __init__(self,app,limit=16384):self.app=app;self.limit=limit
 async def __call__(self,scope,receive,send):
  if scope["type"]!="http":return await self.app(scope,receive,send)
  # A free-chat request may carry a long question plus four previous questions.
  limit=body_limit(scope.get("path"))
  data=bytearray()
  async def read():
   for _ in range(256):
    msg=await receive()
    if msg["type"]=="http.disconnect":return False
    part=msg.get("body",b"")
    if len(data)+len(part)>limit:
     await JSONResponse({"detail":"Слишком большой запрос"},status_code=413)(scope,receive,send);return False
    data.extend(part)
    if not msg.get("more_body",False):return True
   await JSONResponse({"detail":"Слишком много фрагментов"},status_code=413)(scope,receive,send);return False
  try:
   if not await asyncio.wait_for(read(),timeout=45 if limit>131072 else 8):return
  except asyncio.TimeoutError:
   await JSONResponse({"detail":"Тайм-аут запроса"},status_code=408)(scope,receive,send);return
  delivered=False
  async def replay():
   nonlocal delivered
   if delivered:return await receive()
   delivered=True
   return {"type":"http.request","body":bytes(data),"more_body":False}
  return await self.app(scope,replay,send)

WEB=Path(__file__).parent/"web"
DeviceID=Annotated[str,Field(min_length=1,max_length=32,pattern=r"^[A-Z0-9][A-Z0-9_-]*$")]
SampleID=Annotated[str,Field(min_length=8,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")]
Pct=Annotated[float,Field(ge=0,le=100,allow_inf_nan=False)]
class Body(BaseModel):model_config=ConfigDict(extra="forbid")
class Control(Body):
 paused:bool=Field(default=True,strict=True)
class Registration(Body):
 pair:bool=Field(default=False,strict=True)
 allow_repair:bool=Field(default=False,strict=True)
 id:DeviceID
 label:str=Field(min_length=1,max_length=60)
 room:str=Field(min_length=1,max_length=80)
class SystemEvents(Body):
 restarts:int|None=Field(default=None,ge=0,le=30,strict=True)
 disk:int|None=Field(default=None,ge=0,le=30,strict=True)
 crashes:int|None=Field(default=None,ge=0,le=30,strict=True)
ByteCount=Annotated[int,Field(strict=True,ge=0,le=2**53-1)]
class Telemetry(Body):
 ram_total:ByteCount|None=None
 ram_available:ByteCount|None=None
 disk_total:ByteCount|None=None
 disk_free:ByteCount|None=None

 @model_validator(mode="after")
 def check_capacity(self):
  for total,free in ((self.ram_total,self.ram_available),(self.disk_total,self.disk_free)):
   if total is None and free is None:continue
   if not total or free is None or free>total:raise ValueError("Некорректный объём памяти или диска")
  return self

 agent_version:Annotated[str,Field(pattern=r"^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$")]|None=None
 windows_version:Annotated[str,Field(min_length=1,max_length=100,pattern=r"^[^\x00-\x1f<>]{1,100}$")]|None=None
 uptime:Annotated[int,Field(ge=0,le=2000000000,strict=True)]|None=None
 temperature:Annotated[float,Field(ge=0,le=120,allow_inf_nan=False)]|None=None
 disk_health:Literal["healthy","warning","unhealthy","unknown"]|None=None
 network:Annotated[bool,Field(strict=True)]|None=None
 software:list[Annotated[str,Field(min_length=1,max_length=80)]]|None=Field(default=None,max_length=50)
 system_events:SystemEvents|None=None
 diagnostic_id:SampleID|None=None
 sample_id:SampleID
 measured_at:Annotated[float,Field(ge=0,allow_inf_nan=False)]|None=None
 cpu:Pct
 ram:Pct
 disk:Pct
 battery:Pct|None=None
 charging:bool|None=None
 cache_ok:bool
 remediation_enabled:bool=False
class PowerNotice(Body):
 event_id:SampleID
 kind:Literal["suspending","resumed"]
class CommandResult(Body):
 id:Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]
 exit_code:Annotated[int,Field(ge=-2147483648,le=2147483647,strict=True)]
 output:str=Field(default="",max_length=8000)
 error:str=Field(default="",max_length=300)
 truncated:bool=Field(default=False,strict=True)
class Result(Body):
 job_id:Annotated[str,Field(pattern=r"^[a-f0-9]{32}$")]
 success:bool
 detail:str=Field(max_length=300)
class Checkout(Body):
 manual_confirmed: Annotated[bool,Field(strict=True)] = False
 device_id:DeviceID
 borrower:Annotated[str,Field(min_length=1,max_length=32,pattern=r"^[A-Za-z0-9_-]+$")]
class Return(Body):
 device_id:DeviceID
 loan_id:int|None=Field(default=None,gt=0,strict=True)
class Readiness(Body):
 room:str=Field(min_length=1,max_length=80)
 required:int=Field(ge=1,le=200)
 battery:int=Field(ge=0,le=100)
class Sim(Body):
 device_id:DeviceID
 mode:Literal["normal","offline","load","cache","low_battery","low_disk","sleep","wake"]
def create_app(db_path,admin_token,demo=False,clock=None,background=True,ai_config=None,surface="combined",settings_master=None):
 if surface not in ("combined","staff","agent","cloud") or (surface=="agent" and (demo or ai_config is not None)) or (surface=="cloud" and (demo or admin_token is not None)):raise ValueError("Invalid server surface")
 store=Store(db_path,clock=clock) if clock else Store(db_path)
 web_session.init(store.db)
 settings=ModelSettings(store,ai_config,settings_master)
 if demo:store.seed_demo()
 @asynccontextmanager
 async def lifespan(app):
  async def loop():
   count=0
   while True:
    await asyncio.sleep(1)
    try:
     await asyncio.to_thread(store.tick,demo)
     count+=1
     if count%3600==0:await asyncio.to_thread(store.prune)
    except Exception as e:
     print("LabWatch background:",type(e).__name__,flush=True)
  task=asyncio.create_task(loop()) if background else None
  try:yield
  finally:
   if task:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):await task
   store.close()
 app=FastAPI(title="LabWatch",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
 app.add_middleware(BoundedBody)
 app.add_middleware(GZipMiddleware,minimum_size=1024,compresslevel=2)
 app.state.store=store
 app.state.models=settings
 @app.exception_handler(RequestValidationError)
 async def validation(request,exc):
  # Pydantic error details may echo sensitive inputs.
  return JSONResponse({"detail":"Проверьте поля формы, формат ID и длину значений."},status_code=422)
 @app.exception_handler(Fault)
 async def fault(request,exc):
  headers={"Retry-After":str(exc.retry_after)} if hasattr(exc,"retry_after") else {}
  return JSONResponse({"detail":exc.detail},status_code=exc.status,headers=headers)
 @app.middleware("http")
 async def protection(request,call_next):
  # Separate network roles. The agent gateway serves no staff panel or secrets.
  path=request.url.path
  if surface=="agent" and not (request.method=="POST" and (path=="/api/enroll" or re.fullmatch(r"/api/agent/[A-Z0-9][A-Z0-9_-]{0,31}/(telemetry|result|power|control|command-result|apps|apps-result|materials)",path))):
   return JSONResponse({"detail":"Маршрут недоступен"},status_code=404)
  if surface=="staff" and (path.startswith("/api/agent/") or path=="/api/enroll"):
   return JSONResponse({"detail":"Используйте шлюз агентов"},status_code=404)
  if path=="/api/materials" and request.method=="POST":
   # Check access before buffering the larger upload body.
   try:
    auth=request.headers.get("authorization")
    staff(request,account(request,auth),auth)
   except (HTTPException,Fault) as err:
    return JSONResponse({"detail":err.detail},status_code=getattr(err,"status_code",None) or err.status)
  raw=request.headers.get("content-length")
  if raw:
   try:
    if int(raw)>body_limit(path):
     return JSONResponse({"detail":"Слишком большой запрос"},status_code=413)
   except ValueError:return JSONResponse({"detail":"Неверный размер запроса"},status_code=400)
  response=await call_next(request)
  response.headers["Permissions-Policy"]="camera=(self), microphone=(), geolocation=()"
  response.headers["Cache-Control"]="no-store"
  if surface=="cloud":response.headers["Strict-Transport-Security"]="max-age=31536000"
  response.headers["X-Content-Type-Options"]="nosniff"
  response.headers["Referrer-Policy"]="no-referrer"
  response.headers["X-Frame-Options"]="DENY"
  response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
  return response
 def bearer(auth):
  if not auth or not auth.startswith("Bearer ") or len(auth)>180 or not re.fullmatch(r"[A-Za-z0-9_-]+",auth[7:]):raise HTTPException(401,"Требуется действующий ключ")
  return auth[7:]
 def account(request:Request,authorization:Annotated[str|None,Header()]=None):
  if not authorization:raise HTTPException(401,"Требуется вход")
  if authorization.startswith("Tab "):return web_session.resolve(store,request,surface,authorization[4:])
  scopes=[("key:"+login_guard.source(request,surface),login_guard.LIMIT)]
  with store.lock:
   try:token=bearer(authorization)
   except HTTPException:token=None
   if token:
    session=store.db.execute("SELECT id,role FROM sessions s JOIN people p ON p.id=s.owner AND p.token_hash=s.binding WHERE s.hash=? AND expires>?",(digest(token),store.clock())).fetchone()
    if session:return dict(session)
   login_guard.check(store.db,store.clock(),scopes)
   if token:
    if surface=="combined" and admin_token and hmac.compare_digest(token,admin_token):return {"id":"bootstrap","role":"curator"}
    identity=portal.identity(store,token)
    if identity:return identity
   with store.tx() as c:
    login_guard.check(c,store.clock(),scopes)
    login_guard.fail(c,store.clock(),scopes)
  raise HTTPException(401,"Нужен действующий ключ доступа")
 def staff(request:Request,identity:Annotated[dict,Depends(account)],authorization:Annotated[str|None,Header()]=None):
  if identity["role"]!="curator":raise HTTPException(403,"Этот раздел доступен куратору")
  if hasattr(request.state,"web_auth"):return identity|{"credential":request.state.web_auth[2]}
  h=digest(bearer(authorization))
  with store.lock:
   row=store.db.execute("SELECT binding FROM sessions WHERE hash=? AND owner=?",(h,identity["id"])).fetchone()
  return identity|{"credential":row[0] if row else h}
 @app.post("/api/tab")
 def web_login(request:Request,response:Response,user:Annotated[dict,Depends(account)]):
  return web_session.issue(store,request,response,surface,user)
 def actor(identity):return identity["role"]+":"+identity["id"]
 def agent_token(authorization:Annotated[str|None,Header()]=None):return bearer(authorization)
 routes(app,store,staff,account,actor,settings,surface)
 software.routes(app,store,staff,agent_token)
 materials.routes(app,store,staff,agent_token)
 lending.routes(app,store,account,staff,actor)
 @app.get("/")
 def index():return FileResponse(WEB/"index.html")
 @app.get("/health")
 def health():return {"ok":True,"version":__version__}
 @app.get("/api/state")
 def state(request:Request,identity:Annotated[dict,Depends(account)]):
  common={"version":__version__,"staff":identity,"theme":portal.theme(store,identity)}
  with store.lock:
   profile=store.db.execute("SELECT display FROM profiles WHERE owner=?",(identity["id"],)).fetchone()
  if profile:common["staff"]=identity|{"display":profile[0]}
  if identity["role"]=="student":
   return common|{"loans":portal.student_view(store,identity)}
  return store.snapshot()|common|{"reports":lending.reports(store),"demo":demo,"installer":installer_available(request,surface)}|settings.public
 @app.post("/api/devices")
 def register(b:Registration,identity:Annotated[dict,Depends(staff)]):
  label=b.label.strip();room=b.room.strip()
  if not label or not room:raise HTTPException(422,"Название и кабинет не могут быть пустыми")
  if b.pair:return store.begin_pair(b.id,actor(identity),b.allow_repair,new=(label,room))
  return {"id":b.id,"token":store.register(b.id,label,room,actor(identity))}
 @app.post("/api/devices/{id}/rotate-token")
 def rotate_token(id:DeviceID,identity:Annotated[dict,Depends(staff)]):return {"id":id,"token":store.rotate_device(id,actor(identity))}
 @app.post("/api/agent/{id}/control")
 def control(id:DeviceID,b:Control,token:str=Depends(agent_token)):return store.policy(id,token,b.paused)
 @app.post("/api/agent/{id}/telemetry")
 def telemetry(id:DeviceID,b:Telemetry,token:str=Depends(agent_token)):return store.ingest(id,token,b.model_dump())
 @app.post("/api/agent/{id}/power")
 def power(id:DeviceID,b:PowerNotice,token:str=Depends(agent_token)):return store.power_notice(id,token,b.event_id,b.kind)
 @app.post("/api/agent/{id}/result")
 def result(id:DeviceID,b:Result,token:str=Depends(agent_token)):
  store.result(id,token,b.job_id,b.success,b.detail);return {"ok":True}
 @app.post("/api/agent/{id}/command-result")
 def command_result(id:DeviceID,b:CommandResult,token:str=Depends(agent_token)):
  return store.command_result(id,token,b.id,b.exit_code,b.output,b.error,b.truncated)
 @app.post("/api/checkout")
 def checkout(b:Checkout,identity:Annotated[dict,Depends(staff)]):
  store.checkout(b.device_id,b.borrower,actor(identity),manual_confirmed=b.manual_confirmed);return {"ok":True}
 @app.post("/api/return")
 def ret(b:Return,identity:Annotated[dict,Depends(staff)]):
  store.return_device(b.device_id,actor(identity),b.loan_id);return {"ok":True}
 @app.post("/api/readiness",dependencies=[Depends(staff)])
 def ready(b:Readiness):return store.readiness(b.room,b.required,b.battery)
 @app.post("/api/incidents/{id}/approve")
 def approve(id:int,identity:Annotated[dict,Depends(staff)]):return {"job_id":store.approve(id,actor(identity))}
 @app.post("/api/incidents/{id}/escalate")
 def escalate(id:int,identity:Annotated[dict,Depends(staff)]):
  store.escalate(id,actor(identity));return {"ok":True}
 @app.post("/api/incidents/{id}/explain",dependencies=[Depends(staff)])
 def explain(id:int):
  snap=store.snapshot();inc=next((x for x in snap["incidents"] if x["id"]==id),None)
  if not inc:raise HTTPException(404,"Инцидент не найден")
  dev=next((x for x in snap["devices"] if x["id"]==inc["device_id"]),None)
  if not dev:raise HTTPException(404,"Устройство инцидента недоступно")
  metrics={k:dev[k] for k in ("cpu","ram","disk","battery","charging","cache_ok","fresh")}
  return settings.advisor.explain(inc["kind"],inc["diagnosis"],metrics)
 @app.post("/api/sim")
 def sim(b:Sim,identity:Annotated[dict,Depends(staff)]):
  if not demo:raise HTTPException(403,"Тестовый стенд отключён")
  store.set_sim(b.device_id,b.mode,actor(identity));return {"ok":True}
 @app.get("/api/label/{id}",dependencies=[Depends(staff)])
 def label(id:DeviceID,request:Request):
  code=lending.sticker(store,id)
  from reportlab.graphics.barcode.qr import QrCodeWidget
  from reportlab.graphics.shapes import Drawing
  from reportlab.graphics import renderSVG
  origin=panel.ORIGIN if surface=="cloud" and request.url.hostname not in ("127.0.0.1","localhost") else str(request.base_url).rstrip("/")
  qr=QrCodeWidget(origin+"/#take="+code)
  x0,y0,x1,y1=qr.getBounds();size=200
  d=Drawing(size,size,transform=[size/(x1-x0),0,0,size/(y1-y0),-x0*size/(x1-x0),-y0*size/(y1-y0)])
  d.add(qr);body=renderSVG.drawToString(d)
  return Response(body,media_type="image/svg+xml")
 app.mount("/static",StaticFiles(directory=WEB),name="static")
 return app
