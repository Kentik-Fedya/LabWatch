#!/usr/bin/env python3
"""Explicitly launched, read-only host telemetry + one opt-in own-cache recovery."""
import argparse, getpass, json, os, re, shutil, ssl, time, urllib.request, urllib.error, urllib.parse, uuid, ipaddress, threading
from pathlib import Path
try:
 import psutil
except ImportError:
 psutil=None
PSUTIL_ERRORS=(psutil.Error,) if psutil else ()
ACTION="rebuild_own_cache"
CACHE_CONTENT={"schema":1,"kind":"labwatch-private-demo-cache"}
def private_dir(device):
 base=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local"/"share")))/"LabWatchPilot"/device
 base.mkdir(parents=True,exist_ok=True)
 if base.is_symlink() or base.parent.is_symlink():raise SystemExit("Unsafe agent data directory")
 try:os.chmod(base,0o700)
 except OSError:pass
 return base
def cache_ok(root):
 p=root/"agent-cache.json"
 try:
  # Reject symlinks, special files and unexpected content. Never read arbitrary paths.
  if p.is_symlink() or not p.is_file() or p.stat().st_size>4096:return False
  return json.loads(p.read_text(encoding="utf-8"))==CACHE_CONTENT
 except (OSError,ValueError):return False
def rebuild_cache(root):
 """Write a known non-user file only. Atomic replacement, never shell commands."""
 p=root/"agent-cache.json"
 if p.is_symlink() or (p.exists() and not p.is_file()):return False
 temp=root/(".labwatch-"+uuid.uuid4().hex+".tmp")
 try:
  fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(CACHE_CONTENT,f)
  os.replace(temp,p)
  return cache_ok(root)
 except OSError:return False
 finally:
  try:temp.unlink(missing_ok=True)
  except OSError:pass
def approved_action(root,action,enabled):
 if action!=ACTION:return False,"Команда не входит в список разрешённых"
 if not enabled:return False,"Локальное разрешение исправлений выключено"
 try:
  success=rebuild_cache(root)
  return success,"Самопроверка собственного кеша: "+("успешна" if success else "не пройдена")
 except Exception:return False,"Не удалось проверить собственный кеш"
def valid_endpoint(url):
 try:
  a=urllib.parse.urlsplit(url)
  if a.username or a.password or a.query or a.fragment or a.path not in ("","/") or a.scheme not in ("http","https") or not a.hostname:return False
  if a.scheme=="https":return True
  return a.hostname=="localhost" or ipaddress.ip_address(a.hostname).is_loopback
 except ValueError:return False
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def make_client(server,device,token,ca):
 if not valid_endpoint(server):raise ValueError("HTTP разрешён только на localhost; для сети нужен проверенный HTTPS")
 context=ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=context))
 def send(path,body,timeout=8):
  req=urllib.request.Request(server.rstrip("/")+"/api/agent/"+device+"/"+path,
   data=json.dumps(body).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+token},method="POST")
  with opener.open(req,timeout=timeout) as r:
   raw=r.read(65537)
   if len(raw)>65536:raise ValueError("Response too long")
   return json.loads(raw)
 return send
def windows_metrics(root):
 """Standard-library Windows host metrics; managed task needs no pip or third-party code."""
 import ctypes
 from ctypes import wintypes
 k=ctypes.WinDLL("kernel32",use_last_error=True)
 class MEMORY(ctypes.Structure):
  _fields_=[("length",wintypes.DWORD),("load",wintypes.DWORD)]+[(n,ctypes.c_ulonglong) for n in ("totalPhys","availPhys","totalPage","availPage","totalVirtual","availVirtual","availExtended")]
 class POWER(ctypes.Structure):
  _fields_=[("ac",ctypes.c_ubyte),("flag",ctypes.c_ubyte),("percent",ctypes.c_ubyte),("reserved",ctypes.c_ubyte),("remaining",wintypes.DWORD),("full",wintypes.DWORD)]
 def times():
  idle,kernel,user=wintypes.FILETIME(),wintypes.FILETIME(),wintypes.FILETIME()
  if not k.GetSystemTimes(ctypes.byref(idle),ctypes.byref(kernel),ctypes.byref(user)):raise OSError("CPU metrics unavailable")
  return tuple((x.dwHighDateTime<<32)|x.dwLowDateTime for x in (idle,kernel,user))
 before=times();time.sleep(.25);after=times()
 idle,kernel,user=[b-a for a,b in zip(before,after)]
 total=kernel+user
 cpu=max(0,min(100,100*(total-idle)/total)) if total>0 else 0
 memory=MEMORY();memory.length=ctypes.sizeof(memory)
 if not k.GlobalMemoryStatusEx(ctypes.byref(memory)):raise OSError("Memory metrics unavailable")
 power=POWER();battery=charging=None
 if k.GetSystemPowerStatus(ctypes.byref(power)) and power.flag not in (128,255):
  if power.percent<=100:battery=float(power.percent)
  if power.ac in (0,1):charging=bool(power.ac)
 disk=shutil.disk_usage(str(root.anchor or root))
 return cpu,float(memory.load),100*disk.used/disk.total,battery,charging,memory.totalPhys,memory.availPhys,disk

def load_managed_config(path):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.stat().st_size>8192:raise ValueError("Invalid managed configuration file")
 cfg=json.loads(p.read_text(encoding="utf-8-sig"))
 if not isinstance(cfg,dict) or set(cfg)!={"device","server","token","remediation_enabled","custom_ca"}:raise ValueError("Invalid managed configuration fields")
 if not isinstance(cfg["device"],str) or not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}",cfg["device"]):raise ValueError("Invalid device ID")
 if not isinstance(cfg["server"],str) or not valid_endpoint(cfg["server"]) or not cfg["server"].startswith("https://"):raise ValueError("Managed agent requires verified HTTPS")
 if not isinstance(cfg["token"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,100}",cfg["token"]):raise ValueError("Invalid device token")
 if type(cfg["remediation_enabled"]) is not bool or type(cfg["custom_ca"]) is not bool:raise ValueError("Invalid managed settings")
 root=p.parent/"cache"
 if root.is_symlink() or not root.is_dir():raise ValueError("Managed cache directory is missing or unsafe")
 ca=p.parent/"server-ca.pem" if cfg["custom_ca"] else None
 if ca and (ca.is_symlink() or not ca.is_file()):raise ValueError("Invalid CA file")
 return cfg,root,str(ca) if ca else None

class PowerMonitor:
 """Windows power-event subscription, with no control over power policy or user activity."""
 def __init__(self):
  self.signal=threading.Event()
  self.lock=threading.Lock()
  self.latest=None
  self.last=None
  self.handle=None
  self.dll=None
  self.callback=None
  self.params=None
 def note(self,kind):
  now=time.time()
  with self.lock:
   if self.last and self.last[0]==kind and 0<=now-self.last[1]<3:return
   self.last=(kind,now)
   self.latest=(kind,now)
   self.signal.set()
 def take(self):
  with self.lock:
   notice=self.latest
   self.latest=None
   self.signal.clear()
  if not notice:return None
  kind,at=notice
  # Never send an old pre-sleep event after a long suspension.
  if kind=="suspending" and not 0<=time.time()-at<=2:return None
  return {"event_id":uuid.uuid4().hex,"kind":kind}
 def start(self):
  if os.name!="nt":return False
  try:
   import ctypes
   from ctypes import wintypes
   callback_type=ctypes.WINFUNCTYPE(wintypes.ULONG,ctypes.c_void_p,wintypes.ULONG,ctypes.c_void_p)
   class Params(ctypes.Structure):
    _fields_=[("Callback",callback_type),("Context",ctypes.c_void_p)]
   @callback_type
   def notify(context,type_,setting):
    try:
     if type_==4:self.note("suspending")
     elif type_ in (6,7,18):self.note("resumed")
    except Exception:pass
    return 0
   self.callback=notify
   self.params=Params(notify,None)
   self.dll=ctypes.WinDLL("powrprof",use_last_error=True)
   register=self.dll.PowerRegisterSuspendResumeNotification
   register.argtypes=[wintypes.DWORD,ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)]
   register.restype=wintypes.DWORD
   handle=ctypes.c_void_p()
   if register(2,ctypes.byref(self.params),ctypes.byref(handle))!=0:return False
   self.handle=handle
   return True
  except Exception:
   return False
 def close(self):
  if self.handle and self.dll:
   try:
    unregister=self.dll.PowerUnregisterSuspendResumeNotification
    unregister.argtypes=[type(self.handle)]
    unregister(self.handle)
   except (OSError,AttributeError):pass
   self.handle=None

def collect(root,enabled):
 if psutil is None:
  if os.name!="nt":raise OSError("psutil required on this platform")
  cpu,ram,disk,bat,charging,ram_total,ram_available,volume=windows_metrics(root)
 else:
  try:battery=psutil.sensors_battery() if hasattr(psutil,"sensors_battery") else None
  except (OSError,NotImplementedError,psutil.Error):battery=None
  if battery and not 0<=battery.percent<=100:battery=None
  cpu=psutil.cpu_percent(interval=.25);mem=psutil.virtual_memory();volume=psutil.disk_usage(str(root.anchor or root))
  ram,ram_total,ram_available,disk=mem.percent,mem.total,mem.available,volume.percent
  bat=battery.percent if battery else None;charging=battery.power_plugged if battery else None
 return {"sample_id":uuid.uuid4().hex,"measured_at":time.time(),"cpu":cpu,"ram":ram,"disk":disk,"battery":bat,"charging":charging,
  "ram_total":ram_total,"ram_available":ram_available,"disk_total":volume.total,"disk_free":volume.free,
  "cache_ok":cache_ok(root),"remediation_enabled":enabled}
def main():
 p=argparse.ArgumentParser(description="LabWatch explicit local agent")
 p.add_argument("--server",default="http://127.0.0.1:8000");p.add_argument("--device");p.add_argument("--ca-file")
 p.add_argument("--enable-remediation",action="store_true",help="allow ONLY repair of own LabWatch cache, after approval")
 p.add_argument("--demo-cache-error",action="store_true",help="create a harmless invalid private LabWatch cache for the pilot")
 p.add_argument("--once",action="store_true",help="send a single sample and stop")
 p.add_argument("--managed-config",help="administrator-provisioned managed configuration (no token in arguments)")
 a=p.parse_args()
 if a.managed_config:
  if a.device or a.ca_file or a.enable_remediation or a.demo_cache_error or a.server!="http://127.0.0.1:8000":p.error("Managed settings cannot be overridden by interactive flags")
  try:cfg,root,ca=load_managed_config(a.managed_config)
  except (OSError,ValueError,TypeError):raise SystemExit("Managed configuration missing or invalid; contact IT") from None
  device,token,server,enabled=cfg["device"],cfg["token"],cfg["server"],cfg["remediation_enabled"]
 else:
  device=(a.device or input("ID устройства: ")).upper().strip()
  if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}",device):p.error("Invalid device ID")
  if not valid_endpoint(a.server):p.error("Use a local HTTP or validated HTTPS address")
  token=getpass.getpass("Токен устройства: ").strip()
  if not token:p.error("Token required")
  root=private_dir(device);server=a.server;enabled=a.enable_remediation;ca=a.ca_file
 file=root/"agent-cache.json"
 if a.demo_cache_error:
  if file.is_symlink() or (file.exists() and not file.is_file()):p.error("Unsafe cache path")
  file.write_text('{"schema":"demo-invalid"}',encoding="utf-8")
 elif not file.exists() and not file.is_symlink():rebuild_cache(root)
 send=make_client(server,device,token,ca)
 # No service installation, no terminal commands from server, no user files or process list.
 print("LabWatch agent started. Ctrl+C stops it. Remediation:",enabled,flush=True)
 pending=None
 monitor=PowerMonitor()
 print("Power notifications available:",monitor.start(),flush=True)
 try:
  while True:
   t=time.monotonic()
   try:
    notice=monitor.take()
    if notice:
     try:send("power",notice,timeout=1.2 if notice["kind"]=="suspending" else 4)
     except (OSError,ValueError,urllib.error.URLError):pass
     if notice["kind"]=="suspending":
      # Give Windows the opportunity to suspend. Never hold a wake lock.
      monitor.signal.wait(10)
      if a.once:return
      continue
    if pending:
     send("result",pending);pending=None
    data=collect(root,enabled)
    if monitor.signal.is_set():continue
    reply=send("telemetry",data)
    print("Sample accepted:",not reply.get("duplicate",False),flush=True)
    job=reply.get("job")
    if job and isinstance(job,dict) and re.fullmatch(r"[a-f0-9]{32}",str(job.get("id",""))):
     if monitor.signal.is_set():
      # Sleep transition takes priority; server cancels/expires the claimed job.
      continue
     ok,detail=approved_action(root,job.get("action"),enabled)
     pending={"job_id":job["id"],"success":ok,"detail":detail}
     send("result",pending);pending=None
     # A fresh telemetry message verifies the repair, independent of the job result.
     send("telemetry",collect(root,enabled))
    if a.once: return
   except urllib.error.HTTPError as e:
    if e.code in (401,403):raise SystemExit("Авторизация не прошла; проверьте ID и токен")
    if pending and e.code in (404,409):pending=None
    print("HTTP error:",e.code,flush=True)
    if a.once:raise SystemExit(1)
   except (OSError,ValueError,urllib.error.URLError)+PSUTIL_ERRORS as e:
    print("Связь/измерение недоступны; повтор через 10с:",type(e).__name__,flush=True)
    if a.once:raise SystemExit(1)
   monitor.signal.wait(max(0,10-(time.monotonic()-t)))
 except KeyboardInterrupt:print("\nAgent stopped.")
 finally:monitor.close()
if __name__=="__main__":main()
