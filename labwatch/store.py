from . import software, materials
from .errors import Fault
import json, sqlite3, threading, secrets, hashlib, hmac, time, uuid
from contextlib import contextmanager

OFFLINE_AFTER=30
SLEEP_GRACE=24*3600
RESUME_GRACE=30
JOB_TTL=90
ACTIVE_JOBS=("queued","running","verify")
ACTION="rebuild_own_cache"
COMMAND_TTL=90
COMMAND_MAX_LEN=4000
COMMAND_OUTPUT_MAX=8000
COMMAND_RETENTION=7*86400
COMMAND_MIN_VERSION=(0,8,4)
KINDS={
 "windows":("События Windows","За последние 24 часа замечены системные события. Проверьте счётчики в карточке ПК. Это журнал прошлых ошибок, а не доказательство текущей неисправности."),
 "offline":("Нет связи","Сервер не получил свежую телеметрию. Причина неизвестна: сон, выключение, сеть или агент."),
 "cpu":("Устойчивая нагрузка CPU","Три последовательных измерения CPU не ниже 90%. Это нагрузка, а не доказанная поломка."),
 "cache":("Ошибка кеша агента","Самопроверка выявила ошибку собственного служебного кеша LabWatch."),
 "disk":("Мало места на диске","Занято не менее 95% диска. Необходимо проверить причину; файлы пользователя автоматически не удаляются."),
 "ram":("Высокая загрузка памяти","Занято не менее 95% оперативной памяти. Куратору следует проверить нагрузку; агент не завершает процессы."),
 "battery":("Низкий заряд","Заряд ниже базового порога 30%. Подключите устройство к питанию и дождитесь достаточного заряда.")
}
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def version_tuple(value):
 try: return tuple(int(x) for x in str(value or "").split(".")[:3])
 except ValueError: return (0,0,0)
CHECKS=("Get-Service LabWatchHealth","Get-Date")
class Store:
 def __init__(self,path,clock=time.time):
  self.clock=clock; self.lock=threading.RLock()
  self.db=sqlite3.connect(path,check_same_thread=False,timeout=10)
  self.db.row_factory=sqlite3.Row
  with self.lock:
   self.db.executescript("""
   PRAGMA foreign_keys=ON;
   PRAGMA journal_mode=WAL;
   CREATE TABLE IF NOT EXISTS fleet_operations(marker TEXT PRIMARY KEY,completed REAL NOT NULL,removed INTEGER,skipped INTEGER);
   CREATE TABLE IF NOT EXISTS devices(
    id TEXT PRIMARY KEY, label TEXT NOT NULL, room TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('real','sim')), token_hash TEXT,
    created REAL NOT NULL, last_seen REAL, cpu REAL, ram REAL, disk REAL,
    battery REAL, charging INTEGER, cache_ok INTEGER, enabled INTEGER DEFAULT 0,
    high_count INTEGER DEFAULT 0, low_count INTEGER DEFAULT 0,
    sim_mode TEXT DEFAULT 'normal'
   );
   CREATE TABLE IF NOT EXISTS samples(
    device_id TEXT NOT NULL REFERENCES devices(id), sample_id TEXT NOT NULL,
    at REAL NOT NULL, cpu REAL,ram REAL,disk REAL,battery REAL,charging INTEGER,cache_ok INTEGER,
    PRIMARY KEY(device_id,sample_id)
   );
   CREATE INDEX IF NOT EXISTS samples_at ON samples(at);
   CREATE TABLE IF NOT EXISTS power_events(
    device_id TEXT NOT NULL REFERENCES devices(id), event_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('suspending','resumed')), at REAL NOT NULL,
    PRIMARY KEY(device_id,event_id)
   );
   CREATE INDEX IF NOT EXISTS power_events_at ON power_events(at);
   CREATE TABLE IF NOT EXISTS loans(
    id INTEGER PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id),
    borrower TEXT NOT NULL, opened REAL NOT NULL, returned REAL
   );
   CREATE UNIQUE INDEX IF NOT EXISTS open_loan ON loans(device_id) WHERE returned IS NULL;
   CREATE INDEX IF NOT EXISTS learner_open ON loans(borrower) WHERE returned IS NULL;
   CREATE INDEX IF NOT EXISTS loan_history ON loans(opened DESC,id DESC) WHERE returned IS NOT NULL;
   CREATE TABLE IF NOT EXISTS stickers(device_id TEXT PRIMARY KEY REFERENCES devices(id),code TEXT UNIQUE NOT NULL);
   CREATE TRIGGER IF NOT EXISTS forget_sticker AFTER UPDATE OF retired_at ON devices
    WHEN NEW.retired_at IS NOT NULL BEGIN DELETE FROM stickers WHERE device_id=NEW.id; END;
   CREATE TABLE IF NOT EXISTS pupil_reports(id INTEGER PRIMARY KEY,loan_id INTEGER NOT NULL REFERENCES loans(id),
    text TEXT NOT NULL,created REAL NOT NULL,closed REAL);
   CREATE INDEX IF NOT EXISTS reports_by_loan ON pupil_reports(loan_id,closed);
   CREATE INDEX IF NOT EXISTS pending_reports ON pupil_reports(created DESC) WHERE closed IS NULL;
   CREATE TABLE IF NOT EXISTS incidents(
    id INTEGER PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id), kind TEXT NOT NULL,
    opened REAL NOT NULL, updated REAL NOT NULL,resolved REAL,
    human INTEGER DEFAULT 0, note TEXT DEFAULT ''
   );
   CREATE UNIQUE INDEX IF NOT EXISTS open_incident ON incidents(device_id,kind) WHERE resolved IS NULL;
   CREATE TABLE IF NOT EXISTS jobs(
    id TEXT PRIMARY KEY, incident_id INTEGER NOT NULL REFERENCES incidents(id),device_id TEXT NOT NULL REFERENCES devices(id),
    action TEXT NOT NULL,status TEXT NOT NULL,created REAL NOT NULL,deadline REAL NOT NULL,updated REAL NOT NULL,
    detail TEXT DEFAULT ''
   );
   CREATE UNIQUE INDEX IF NOT EXISTS active_job ON jobs(device_id) WHERE status IN ('queued','running','verify');
   CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at REAL NOT NULL,actor TEXT NOT NULL,event TEXT NOT NULL,device_id TEXT,detail TEXT NOT NULL);
   CREATE TABLE IF NOT EXISTS enrollment(
    device_id TEXT PRIMARY KEY REFERENCES devices(id), code_hash TEXT NOT NULL UNIQUE,
    expires REAL NOT NULL, allow_repair INTEGER NOT NULL DEFAULT 0
   );
   CREATE TABLE IF NOT EXISTS staff(
    id TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('admin','curator')),
    token_hash TEXT NOT NULL UNIQUE, active INTEGER NOT NULL DEFAULT 1
   );
   CREATE TABLE IF NOT EXISTS commands(
    id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES devices(id),
    actor TEXT NOT NULL, command TEXT NOT NULL, status TEXT NOT NULL,
    created REAL NOT NULL, updated REAL NOT NULL, finished REAL,
    exit_code INTEGER, output TEXT NOT NULL DEFAULT '', truncated INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
   );
   CREATE INDEX IF NOT EXISTS commands_device ON commands(device_id,created DESC);
   """)
   from . import portal
   portal.init(self.db)
   software.init(self.db)
   materials.init(self.db)
   # Additive migration; transaction serializes concurrent gateway/panel startup.
   with self.tx() as c:
    columns={r["name"] for r in c.execute("PRAGMA table_info(devices)")}
    for name,typ in (("power_hint","TEXT"),("power_at","REAL"),("agent_version","TEXT"),("system_events","TEXT"),("events_at","REAL"),("diagnostic_id","TEXT"),("diagnostic_at","REAL"),("checked_at","REAL"),("paused","INTEGER DEFAULT 0"),("control_at","REAL"),("paired_at","REAL"),("retired_at","REAL"),("windows_version","TEXT"),("uptime","INTEGER"),("network","INTEGER"),("software","TEXT"),("software_at","REAL"),("temperature","REAL"),("disk_health","TEXT"),
                     ("ram_total","INTEGER"),("ram_available","INTEGER"),("disk_total","INTEGER"),("disk_free","INTEGER")):
     if name not in columns:c.execute("ALTER TABLE devices ADD COLUMN "+name+" "+typ)
 def close(self):
  with self.lock: self.db.close()
 @contextmanager
 def tx(self):
  with self.lock:
   try:
    self.db.execute("BEGIN IMMEDIATE"); yield self.db; self.db.commit()
   except Exception: self.db.rollback(); raise
 def _log(self,c,actor,event,device=None,detail=""):
  c.execute("INSERT INTO audit(at,actor,event,device_id,detail) VALUES(?,?,?,?,?)",(self.clock(),actor,event,device,detail[:500]))
 def _device(self,c,id):
  d=c.execute("SELECT * FROM devices WHERE retired_at IS NULL AND id=?",(id,)).fetchone()
  if not d: raise Fault(404,"Устройство не найдено")
  return d
 def _loan(self,c,id): return c.execute("SELECT * FROM loans WHERE device_id=? AND returned IS NULL",(id,)).fetchone()
 def _job(self,c,id): return c.execute("SELECT * FROM jobs WHERE device_id=? AND status IN ('queued','running','verify')",(id,)).fetchone()
 def _fresh(self,d,now=None):
  return not d["paused"] and d["power_hint"] is None and d["last_seen"] is not None and 0<=(self.clock() if now is None else now)-d["last_seen"]<OFFLINE_AFTER
 def _power_state(self,d,now=None):
  if d["power_at"] is None:return None
  age=(self.clock() if now is None else now)-d["power_at"]
  if d["power_hint"]=="suspending" and 0<=age<SLEEP_GRACE:return "sleep_expected"
  if d["power_hint"]=="resumed" and 0<=age<RESUME_GRACE:return "waking"
  return None
 def _missing(self,d):
  return not d["paused"] and (d["last_seen"] is not None or d["power_at"] is not None) and not self._fresh(d) and self._power_state(d) is None
 def _power_notice(self,c,id,event_id,kind):
  d=self._device(c,id); now=self.clock()
  if kind not in ("suspending","resumed"):raise Fault(422,"Неизвестное событие питания")
  if c.execute("SELECT 1 FROM power_events WHERE device_id=? AND event_id=?",(id,event_id)).fetchone():return {"duplicate":True}
  c.execute("INSERT INTO power_events(device_id,event_id,kind,at) VALUES(?,?,?,?)",(id,event_id,kind,now))
  # Repeated notices cannot indefinitely extend the planned-sleep grace.
  if d["power_hint"]==kind:return {"duplicate":True}
  if d["power_hint"]!=kind:
   c.execute("UPDATE devices SET power_hint=?,power_at=?,high_count=0,low_count=0 WHERE id=?",(kind,now,id))
   self._log(c,"agent" if d["kind"]=="real" else "system","power_"+kind,id,
    "Получено уведомление о переходе ко сну; текущие измерения не подтверждены" if kind=="suspending" else "Получено уведомление о пробуждении; ожидается свежая телеметрия")
  # Receipt confirms only communication, not OS availability or a current battery level.
  self._resolve(c,id,"offline")
  if kind=="suspending":
   # Do not execute an old approval after a sleep transition.
   c.execute("UPDATE incidents SET human=1,note='Переход ко сну: подтвердите состояние вручную' WHERE id IN (SELECT incident_id FROM jobs WHERE device_id=? AND status IN ('queued','running','verify'))",(id,))
   c.execute("UPDATE jobs SET status='cancelled',updated=?,detail='Переход ко сну: требуется новая проверка' WHERE device_id=? AND status IN ('queued','running','verify')",(now,id))
  return {"duplicate":False}
 def power_notice(self,id,token,event_id,kind):
  with self.tx() as c:
   self.authorize(id,token)
   if self._device(c,id)["paused"]:return {"paused":True}
   return self._power_notice(c,id,event_id,kind)
 def issue_staff(self,id,role,rotate=False):
  import re
  if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}",id) or role not in ("admin","curator") or id.lower()=="bootstrap":raise Fault(422,"Недопустимый ID или роль сотрудника")
  token=secrets.token_urlsafe(36)
  with self.tx() as c:
   if c.execute("SELECT id FROM pupils WHERE id=? COLLATE NOCASE",(id,)).fetchone():raise Fault(409,"Этот ID принадлежит ученику")
   old=c.execute("SELECT id FROM staff WHERE id=?",(id,)).fetchone()
   if old and not rotate:raise Fault(409,"Сотрудник уже существует; используйте ротацию")
   if rotate and not old:raise Fault(404,"Сотрудник не найден")
   if old:c.execute("UPDATE staff SET role=?,token_hash=?,active=1 WHERE id=?",(role,digest(token),id))
   else:c.execute("INSERT INTO staff(id,role,token_hash) VALUES(?,?,?)",(id,role,digest(token)))
   self._log(c,"server-admin","staff_issued",None,id+" / "+role)
  return token
 def revoke_staff(self,id):
  with self.tx() as c:
   if not c.execute("UPDATE staff SET active=0 WHERE id=? AND active=1",(id,)).rowcount:raise Fault(404,"Активный сотрудник не найден")
   self._log(c,"server-admin","staff_revoked",None,id)
 def list_staff(self):
  with self.lock:return [dict(r) for r in self.db.execute("SELECT id,'curator' AS role,active FROM staff ORDER BY id")]
 def staff_access(self,token):
  with self.lock:
   r=self.db.execute("SELECT id,'curator' AS role FROM staff WHERE token_hash=? AND active=1",(digest(token),)).fetchone()
   return dict(r) if r else None
 def is_internal_key(self,token):
  with self.lock:
   value=digest(token)
   return self.db.execute("SELECT 1 FROM staff WHERE token_hash=? UNION ALL SELECT 1 FROM devices WHERE token_hash=? UNION ALL SELECT 1 FROM pupils WHERE token_hash=? UNION ALL SELECT 1 FROM sessions WHERE hash=? LIMIT 1",(value,value,value,value)).fetchone() is not None
 def policy(self,id,token,agent_paused=True):
  with self.tx() as c:
   self.authorize(id,token)
   d=self._device(c,id)
   now=self.clock()
   self._expire_commands(c)
   if d["paused"]:
    if agent_paused and (d["control_at"] is None or now-d["control_at"]>=60):
     c.execute("UPDATE devices SET control_at=? WHERE id=? AND paused=1 AND token_hash=?",(now,id,digest(token)))
    return {"paused":True}
   result={"paused":False}
   lesson=materials.pending(c,d,now)
   if lesson:result["lesson"]=lesson
   if d["diagnostic_id"] and now-d["diagnostic_at"]<60:
    result["diagnostic_id"]=d["diagnostic_id"]
   cmd=c.execute("SELECT * FROM commands WHERE device_id=? AND status='queued' ORDER BY created,id LIMIT 1",(id,)).fetchone()
   if not cmd:
    package=software.portable_pending(c,d,self,now)
    if package:result["edition"]=package
   if cmd and cmd["command"] in CHECKS:
    c.execute("UPDATE commands SET status='running',updated=? WHERE id=?",(now,cmd["id"]))
    self._log(c,"agent","command_started",id,cmd["id"])
    result["command"]={"id":cmd["id"],"text":cmd["command"]}
   return result
 def pause(self,id,paused,actor):
  with self.tx() as c:
   d=self._device(c,id)
   if not d["agent_version"] or not d["token_hash"]:raise Fault(409,"Нужен подключённый агент v0.7 или новее")
   if self._job(c,id) or software.installing(c,id) or self._command_active(c,id):raise Fault(409,"Дождитесь завершения работы на ПК")
   if bool(d["paused"])!=paused:
    c.execute("UPDATE devices SET paused=?,last_seen=NULL,control_at=NULL,power_at=NULL,power_hint=NULL,diagnostic_id=NULL,high_count=0,low_count=0 WHERE id=?",(paused,id))
    self._resolve(c,id,"offline")
    self._log(c,actor,"paused" if paused else "resumed",id,"Изменён режим сбора")
   return {"paused":paused}
 def _start_check(self,c,d,actor,now):
  if not self._fresh(d,now):raise Fault(409,"Нужна свежая связь с ПК. Проверьте его питание и сеть.")
  if not d["agent_version"] or not d["token_hash"]:raise Fault(409,"Для проверки нужен новый Windows-агент.")
  if d["diagnostic_at"] and now-d["diagnostic_at"]<20:
   raise Fault(429,"Дождитесь результата. Новый запрос доступен через 20 секунд.")
  if d["diagnostic_id"] and now-d["diagnostic_at"]<60:
   raise Fault(429,"Предыдущая проверка ещё идёт.")
  c.execute("UPDATE devices SET diagnostic_id=?,diagnostic_at=? WHERE id=?",(uuid.uuid4().hex,now,d["id"]))
  self._log(c,actor,"check_requested",d["id"],"Запрошен внеочередной замер")
 def request_diagnostics(self,id,actor):
  with self.tx() as c:
   now=self.clock()
   self._start_check(c,self._device(c,id),actor,now)
   return {"ok":True,"expires":now+60}
 def check_group(self,actor,room=None):
  # Only existing enrolled Windows agents can receive the built-in check.
  with self.tx() as c:
   group=c.execute("SELECT * FROM devices WHERE retired_at IS NULL AND kind='real' ORDER BY id").fetchall()
   if room is not None:
    group=[d for d in group if d["room"].strip().casefold() in (room.casefold(),"кабинет "+room.casefold())]
   if not group:raise Fault(404,"В этой группе нет зарегистрированных ноутбуков.")
   if len(group)>200:raise Fault(422,"Уточните кабинет для проверки до 200 ПК.")
   now=self.clock(); targets=[]; skipped=[]
   for d in group:
    try:self._start_check(c,d,actor,now)
    except Fault as exc:
     if exc.status not in (409,429):raise
     skipped.append(d["id"])
    else:targets.append(d["id"])
   return {"requested":now,"expires":now+60,"targets":targets,"skipped":skipped}
 def _retire(self,c,id,actor,remove):
  d=self._device(c,id)
  if d["kind"]!="real" or self._job(c,id) or self._loan(c,id) or software.installing(c,id):
   raise Fault(409,"Сначала завершите выдачу, исправление или установку на ПК.")
  now=self.clock()
  if remove:
   archived=c.execute("""UPDATE pupil_reports SET closed=? WHERE closed IS NULL
     AND loan_id IN (SELECT id FROM loans WHERE device_id=?)""",(now,id)).rowcount
   if archived:self._log(c,actor,"reports_archived",id,str(archived))
  c.execute("UPDATE software_jobs SET state='cancelled',changed=?,binding=NULL WHERE device=? AND state IN ('waiting','manual')",(now,id))
  c.execute("UPDATE commands SET status='cancelled',updated=?,finished=?,error='Доступ агента отозван' WHERE device_id=? AND status IN ('queued','running')",(now,now,id))
  c.execute("DELETE FROM enrollment WHERE device_id=?",(id,))
  c.execute("""UPDATE devices SET token_hash=NULL,paired_at=NULL,last_seen=NULL,paused=0,control_at=NULL,
    power_at=NULL,power_hint=NULL,enabled=0,agent_version=NULL,diagnostic_id=NULL,diagnostic_at=NULL,
    events_at=NULL,checked_at=NULL,system_events=NULL,high_count=0,low_count=0,cpu=NULL,ram=NULL,
    windows_version=NULL,uptime=NULL,network=NULL,software=NULL,software_at=NULL,temperature=NULL,disk_health=NULL,
    ram_total=NULL,ram_available=NULL,disk_total=NULL,disk_free=NULL,disk=NULL,battery=NULL,charging=NULL,cache_ok=NULL,retired_at=? WHERE id=?""",(now if remove else None,id))
  c.execute("UPDATE incidents SET resolved=?,updated=?,note='Привязка агента прекращена' WHERE device_id=? AND resolved IS NULL",(now,now,id))
  self._log(c,actor,"removed" if remove else "detached",id,"Устройство удалено из парка" if remove else "Доступ агента отозван")
 def edit_device(self,id,label,room,actor):
  label=label.strip();room=room.strip()
  if not label or not room:raise Fault(422,"Название и кабинет не могут быть пустыми")
  with self.tx() as c:
   d=self._device(c,id)
   if label!=d["label"] or room!=d["room"]:
    c.execute("UPDATE devices SET label=?,room=? WHERE id=?",(label,room,id))
    self._log(c,actor,"device_edited",id,"Изменены название или кабинет")
   return {"id":id,"label":label,"room":room}
 def _command_active(self,c,id):
  return c.execute("SELECT 1 FROM commands WHERE device_id=? AND status IN ('queued','running')",(id,)).fetchone() is not None
 def _expire_commands(self,c):
  now=self.clock()
  c.execute("UPDATE commands SET status='expired',updated=?,finished=?,error='Агент не получил команду вовремя' WHERE status='queued' AND created<?",(now,now,now-COMMAND_TTL))
  c.execute("UPDATE commands SET status='failed',updated=?,finished=?,error='Нет ответа от агента' WHERE status='running' AND updated<?",(now,now,now-COMMAND_TTL*2))
 def queue_command(self,id,text,actor):
  text=(text or "").strip()
  if not text:raise Fault(422,"Введите команду")
  if len(text)>COMMAND_MAX_LEN:raise Fault(422,"Команда длиннее "+str(COMMAND_MAX_LEN)+" символов")
  if "\x00" in text:raise Fault(422,"Команда содержит недопустимый символ")
  with self.tx() as c:
   now=self.clock(); self._expire_commands(c); d=self._device(c,id)
   if d["kind"]!="real" or not d["token_hash"]:raise Fault(409,"Нужен подключённый Windows-агент")
   if d["paused"]:raise Fault(409,"Сбор приостановлен: сначала возобновите агент")
   if not self._fresh(d,now):raise Fault(409,"Нужна свежая связь с ПК. Проверьте питание и сеть.")
   if version_tuple(d["agent_version"])<COMMAND_MIN_VERSION:raise Fault(409,"Обновите агента до версии 0.8.4 или новее.")
   if self._loan(c,id) or self._job(c,id) or software.installing(c,id):raise Fault(409,"Ноутбук занят")
   if self._command_active(c,id):raise Fault(409,"Предыдущая команда ещё выполняется")
   if text not in CHECKS:raise Fault(422,"Доступны только проверка службы и времени ПК")
   cid=uuid.uuid4().hex
   c.execute("INSERT INTO commands(id,device_id,actor,command,status,created,updated) VALUES(?,?,?,?, 'queued',?,?)",(cid,id,actor,text,now,now))
   self._log(c,actor,"command_queued",id,cid+" · "+str(len(text))+" символов")
   return {"id":cid,"status":"queued","expires":now+COMMAND_TTL}
 def commands(self,id,limit=20):
  with self.tx() as c:
   self._device(c,id); self._expire_commands(c)
   rows=c.execute("SELECT id,command,status,created,updated,finished,exit_code,output,truncated,error,actor FROM commands WHERE device_id=? ORDER BY created DESC,id DESC LIMIT ?",(id,max(1,min(int(limit),50)))).fetchall()
   return [dict(r) for r in rows]
 def cancel_command(self,id,actor):
  with self.tx() as c:
   self._expire_commands(c)
   row=c.execute("SELECT * FROM commands WHERE id=?",(id,)).fetchone()
   if not row:raise Fault(404,"Команда не найдена")
   if row["status"]!="queued":raise Fault(409,"Команду уже нельзя отменить")
   now=self.clock()
   c.execute("UPDATE commands SET status='cancelled',updated=?,finished=?,error='Отменено сотрудником' WHERE id=?",(now,now,id))
   self._log(c,actor,"command_cancelled",row["device_id"],id)
   return {"ok":True}
 def command_result(self,id,token,cid,exit_code,output,error,truncated):
  output=(output or "")[:COMMAND_OUTPUT_MAX]; error=(error or "").strip()[:300]
  with self.tx() as c:
   self.authorize(id,token)
   self._expire_commands(c)
   row=c.execute("SELECT * FROM commands WHERE id=? AND device_id=?",(cid,id)).fetchone()
   if not row:raise Fault(404,"Команда не найдена")
   if row["status"] in ("done","failed"):return {"ok":True,"duplicate":True}
   if row["status"]!="running":raise Fault(409,"Команда уже отменена или истекла")
   now=self.clock(); status="done" if exit_code==0 else "failed"
   if status=="failed" and not error:error="Код выхода "+str(exit_code)
   c.execute("UPDATE commands SET status=?,updated=?,finished=?,exit_code=?,output=?,truncated=?,error=? WHERE id=?",(status,now,now,exit_code,output,int(bool(truncated)),error,cid))
   self._log(c,"agent","command_result",id,cid+" / "+status)
   return {"ok":True,"status":status}
 def detach(self,id,actor,remove=False):
  with self.tx() as c:self._retire(c,id,actor,remove)
 def retire_before(self,cutoff):
  # Operator-only, single-use maintenance. Never affects devices added,
  # re-paired or used after the specified instant. No web route invokes it.
  if not 0<cutoff<=self.clock():raise ValueError("Invalid retirement cutoff")
  marker="retire:"+str(cutoff)
  with self.tx() as c:
   if c.execute("SELECT 1 FROM fleet_operations WHERE marker=?",(marker,)).fetchone():return None
   removed=skipped=0
   rows=c.execute("SELECT * FROM devices WHERE retired_at IS NULL AND kind='real' AND created<=?",(cutoff,)).fetchall()
   for d in rows:
    id=d["id"]
    if max(d["paired_at"] or 0,d["last_seen"] or 0)>cutoff or c.execute("SELECT 1 FROM audit WHERE device_id=? AND at>? AND event IN ('paired','pair_requested','device_token_rotated','checkout','checkout_manual')",(id,cutoff)).fetchone():
     skipped+=1
     continue
    try:self._retire(c,id,"server-admin",True)
    except Fault as exc:
     if exc.status!=409:raise
     skipped+=1
    else:removed+=1
   c.execute("INSERT INTO fleet_operations VALUES (?,?,?,?)",(marker,self.clock(),removed,skipped))
   return removed,skipped,c.execute("SELECT COUNT(*) FROM devices WHERE kind='real' AND retired_at IS NULL").fetchone()[0]
 def _new_device(self,c,id,label,room,token_hash):
  if not c.execute("""INSERT INTO devices(id,label,room,kind,token_hash,created) VALUES(?,?,?,'real',?,?)
    ON CONFLICT(id) DO UPDATE SET retired_at=NULL,label=excluded.label,room=excluded.room,
    created=excluded.created,token_hash=excluded.token_hash WHERE devices.retired_at IS NOT NULL AND devices.kind='real'""",
    (id,label,room,token_hash,self.clock())).rowcount:
   raise Fault(409,"Этот ID уже зарегистрирован. Откройте устройство и выберите «Подключить заново».")
  c.execute("INSERT INTO stickers VALUES (?,?)",(id,secrets.token_urlsafe(18)))
 def begin_pair(self,id,actor,allow_repair=False,*,new=None):
  code="LW-"+secrets.token_urlsafe(24)
  expires=self.clock()+600
  with self.tx() as c:
   if new:
    self._new_device(c,id,new[0],new[1],None)
    self._log(c,actor,"registered",id,"Устройство ожидает первого подключения")
   d=self._device(c,id)
   if d["kind"]!="real":raise Fault(403,"Нужен реальный агент")
   if self._loan(c,id) or self._job(c,id) or software.installing(c,id):raise Fault(409,"Сначала завершите выдачу или работу с ПК")
   c.execute("INSERT OR REPLACE INTO enrollment(device_id,code_hash,expires,allow_repair) VALUES(?,?,?,?)",(id,digest(code),expires,int(allow_repair)))
   self._log(c,actor,"pair_requested",id,"Код на 10 минут")
  return {"id":id,"pair_code":code,"expires":expires}
 def _get_pair(self,c,code):
  row=c.execute("SELECT * FROM enrollment WHERE code_hash=? AND expires>?",(digest(code),self.clock())).fetchone()
  if not row:raise Fault(410,"Код недействителен, уже использован или истёк. Создайте новый код.")
  return row
 def check_pair(self,code):
  with self.lock:return self._get_pair(self.db,code)["device_id"]
 def enroll(self,code):
  token=secrets.token_urlsafe(32)
  with self.tx() as c:
   row=self._get_pair(c,code)
   id=row["device_id"]
   if self._loan(c,id) or self._job(c,id) or software.installing(c,id):raise Fault(409,"Сначала завершите выдачу или работу с ПК")
   c.execute("UPDATE software_jobs SET state='cancelled',changed=? WHERE device=? AND state IN ('waiting','manual')",(self.clock(),id))
   c.execute("UPDATE commands SET status='cancelled',updated=?,finished=?,error='Повторная привязка агента' WHERE device_id=? AND status IN ('queued','running')",(self.clock(),self.clock(),id))
   c.execute("DELETE FROM enrollment WHERE device_id=?",(id,))
   c.execute("UPDATE devices SET token_hash=?,paired_at=NULL,last_seen=NULL,paused=0,control_at=NULL,agent_version=NULL,diagnostic_id=NULL,diagnostic_at=NULL,checked_at=NULL,system_events=NULL,events_at=NULL,power_hint=NULL,power_at=NULL,enabled=0,high_count=0,low_count=0,windows_version=NULL,uptime=NULL,network=NULL,software=NULL,software_at=NULL,temperature=NULL,disk_health=NULL WHERE id=?",(digest(token),id))
   c.execute("UPDATE devices SET paired_at=? WHERE id=?",(self.clock(),id))
   self._log(c,"agent","paired",id,"Агент получил индивидуальный доступ")
   return {"device":id,"token":token,"remediation_enabled":bool(row["allow_repair"])}
 def register(self,id,label,room,actor="admin"):
  token=secrets.token_urlsafe(32)
  with self.tx() as c:
   self._new_device(c,id,label,room,digest(token))
   self._log(c,actor,"registered",id,"Создан уникальный токен устройства")
  return token
 def rotate_device(self,id,actor="admin"):
  token=secrets.token_urlsafe(32)
  with self.tx() as c:
   d=self._device(c,id)
   if d["kind"]!="real":raise Fault(403,"Нужен реальный агент")
   c.execute("UPDATE devices SET token_hash=?,paired_at=NULL,last_seen=NULL,paused=0,control_at=NULL,agent_version=NULL,diagnostic_id=NULL,diagnostic_at=NULL,checked_at=NULL,system_events=NULL,events_at=NULL,power_hint=NULL,power_at=NULL,enabled=0,high_count=0,low_count=0,windows_version=NULL,uptime=NULL,network=NULL,software=NULL,software_at=NULL,temperature=NULL,disk_health=NULL WHERE id=?",(digest(token),id))
   c.execute("UPDATE commands SET status='cancelled',updated=?,finished=?,error='Токен устройства сменён' WHERE device_id=? AND status IN ('queued','running')",(self.clock(),self.clock(),id))
   c.execute("UPDATE incidents SET human=1,note='Токен сменён: требуется проверка человеком' WHERE id IN (SELECT incident_id FROM jobs WHERE device_id=? AND status IN ('queued','running','verify'))",(id,))
   c.execute("UPDATE jobs SET status='cancelled',updated=?,detail='Токен устройства сменён' WHERE device_id=? AND status IN ('queued','running','verify')",(self.clock(),id))
   c.execute("UPDATE software_jobs SET state='cancelled',changed=? WHERE device=? AND state IN ('waiting','manual')",(self.clock(),id))
   c.execute("DELETE FROM enrollment WHERE device_id=?",(id,))
   self._log(c,actor,"device_token_rotated",id,"Старый токен отозван")
  return token
 def authorize(self,id,token):
  with self.lock:
   d=self.db.execute("SELECT token_hash,kind FROM devices WHERE id=?",(id,)).fetchone()
   if not d or d["kind"]!="real" or not d["token_hash"] or not hmac.compare_digest(d["token_hash"],digest(token)):
    raise Fault(401,"Неверный токен устройства")
 def _open(self,c,id,kind):
  now=self.clock()
  old=c.execute("SELECT id FROM incidents WHERE device_id=? AND kind=? AND resolved IS NULL",(id,kind)).fetchone()
  if old:
   c.execute("UPDATE incidents SET updated=? WHERE id=?",(now,old["id"])); return old["id"]
  cur=c.execute("INSERT INTO incidents(device_id,kind,opened,updated) VALUES(?,?,?,?)",(id,kind,now,now))
  self._log(c,"system","incident_open",id,KINDS[kind][0]); return cur.lastrowid
 def _resolve(self,c,id,kind):
  inc=c.execute("SELECT id FROM incidents WHERE device_id=? AND kind=? AND resolved IS NULL",(id,kind)).fetchone()
  if inc:
   # Fresh telemetry resolves the condition; a job already reporting success is independently verified.
   c.execute("UPDATE incidents SET resolved=?,updated=? WHERE id=?",(self.clock(),self.clock(),inc["id"]))
   c.execute("UPDATE jobs SET status='succeeded',updated=?,detail='Подтверждено новой телеметрией' WHERE incident_id=? AND status='verify'",(self.clock(),inc["id"]))
   c.execute("UPDATE jobs SET status='cancelled',updated=?,detail='Условие больше не наблюдается' WHERE incident_id=? AND status IN ('queued','running')",(self.clock(),inc["id"]))
   self._log(c,"system","incident_resolved",id,KINDS[kind][0])
 def _expire(self,c):
  self._expire_commands(c)
  c.execute("UPDATE software_jobs SET state='unconfirmed' WHERE state='running' AND changed<?",(self.clock()-3600,))
  now=self.clock()
  expired=c.execute("SELECT * FROM jobs WHERE status IN ('queued','running','verify') AND deadline<=?",(now,)).fetchall()
  for j in expired:
   c.execute("UPDATE jobs SET status='failed',updated=?,detail='Истёк срок выполнения или проверки' WHERE id=?",(now,j["id"]))
   c.execute("UPDATE incidents SET human=1,note='Тайм-аут: требуется проверка человеком' WHERE id=? AND resolved IS NULL",(j["incident_id"],))
   self._log(c,"system","recovery_timeout",j["device_id"],j["id"])
 def _claim(self,c,id):
  d=self._device(c,id); j=self._job(c,id)
  if not j or j["status"]!="queued" or not self._fresh(d) or not d["enabled"] or self._loan(c,id): return None
  if j["deadline"]<=self.clock(): return None
  c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?",(self.clock(),j["id"]))
  self._log(c,"agent","recovery_started",id,j["action"])
  return {"id":j["id"],"action":j["action"]}
 def _ingest(self,c,id,s,claim=True):
  d=self._device(c,id); now=self.clock(); self._expire(c)
  if d["paused"]:
   return {"paused":True,"job":None}
  if d["kind"]=="real" and s.get("measured_at") is not None and abs(now-s["measured_at"])>45:
   raise Fault(409,"Просроченная телеметрия или неверное время устройства")
  exists=c.execute("SELECT 1 FROM samples WHERE device_id=? AND sample_id=?",(id,s["sample_id"])).fetchone()
  if exists: return {"duplicate":True,"job":None}
  c.execute("INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?)",(id,s["sample_id"],now,s["cpu"],s["ram"],s["disk"],s.get("battery"),s.get("charging"),s["cache_ok"]))
  contiguous=d["power_hint"] is None and d["last_seen"] is not None and 0<=now-d["last_seen"]<=15
  # Real consecutive measurements must be spaced; no burst may artificially trigger high CPU.
  enough=d["power_hint"] is not None or d["last_seen"] is None or now-d["last_seen"]>=5
  high=((d["high_count"] if contiguous else 0)+1 if s["cpu"]>=90 else 0) if enough else d["high_count"]
  low=((d["low_count"] if contiguous else 0)+1 if s["cpu"]<80 else 0) if enough else d["low_count"]
  # Always break the respective streak on a contradictory value.
  if s["cpu"]<90: high=0
  if s["cpu"]>=80: low=0
  c.execute("UPDATE devices SET last_seen=?,cpu=?,ram=?,disk=?,battery=?,charging=?,cache_ok=?,enabled=?,high_count=?,low_count=?,power_hint=NULL WHERE id=?",
   (now,s["cpu"],s["ram"],s["disk"],s.get("battery"),s.get("charging"),s["cache_ok"],s.get("remediation_enabled",False),high,low,id))
  if s.get("agent_version"):
   c.execute("UPDATE devices SET agent_version=? WHERE id=?",(s["agent_version"],id))
  if s.get("system_events") is not None:
   events=s["system_events"]
   c.execute("UPDATE devices SET system_events=?,events_at=? WHERE id=?",(json.dumps(events),now,id))
   if any(events.values()):self._open(c,id,"windows")
   elif all(n is not None for n in events.values()):self._resolve(c,id,"windows")
  if s.get("windows_version") is not None:
   c.execute("UPDATE devices SET windows_version=? WHERE id=?",(s["windows_version"],id))
  if s.get("uptime") is not None:
   c.execute("UPDATE devices SET uptime=? WHERE id=?",(s["uptime"],id))
  if s.get("network") is not None:
   c.execute("UPDATE devices SET network=? WHERE id=?",(int(s["network"]),id))
  if s.get("software") is not None:
   c.execute("UPDATE devices SET software=?,software_at=? WHERE id=?",(json.dumps(s["software"],ensure_ascii=False),now,id))
  # Hardware values describe the current sample only: keep the newest reading and
  # clear the field when the agent could not read it this time, so stale SMART or
  # thermal data never outlives the device that reported it.
  c.execute("UPDATE devices SET temperature=?,disk_health=?,ram_total=?,ram_available=?,disk_total=?,disk_free=? WHERE id=?",
   (s.get("temperature"),s.get("disk_health"),s.get("ram_total"),s.get("ram_available"),s.get("disk_total"),s.get("disk_free"),id))
  diagnostic=d["diagnostic_id"]
  if diagnostic and now-d["diagnostic_at"]>=60:diagnostic=None
  if diagnostic and s.get("diagnostic_id")==diagnostic and s.get("system_events") is not None:
   c.execute("UPDATE devices SET diagnostic_id=NULL,checked_at=? WHERE id=?",(now,id))
   self._log(c,"agent","check_completed",id,"Получен внеочередной замер")
   diagnostic=None
  if d["power_hint"] is not None:
   self._log(c,"agent" if d["kind"]=="real" else "system","power_telemetry_restored",id,"Получена новая телеметрия после паузы")
  self._resolve(c,id,"offline")
  if high>=3:self._open(c,id,"cpu")
  if low>=2:self._resolve(c,id,"cpu")
  if s["disk"]>=95:self._open(c,id,"disk")
  elif s["disk"]<90:self._resolve(c,id,"disk")
  if s["ram"]>=95:self._open(c,id,"ram")
  else:self._resolve(c,id,"ram")
  if s.get("battery") is not None:
   if s["battery"]<30:self._open(c,id,"battery")
   else:self._resolve(c,id,"battery")
  if not s["cache_ok"]:self._open(c,id,"cache")
  else:self._resolve(c,id,"cache")
  return {"duplicate":False,"job":self._claim(c,id) if claim else None} | ({"diagnostic_id":diagnostic} if diagnostic else {})
 def ingest(self,id,token,s):
  with self.tx() as c:
   self.authorize(id,token)
   return self._ingest(c,id,s)
 def _result(self,c,id,job_id,success,detail):
  self._expire(c)
  j=c.execute("SELECT * FROM jobs WHERE id=? AND device_id=?",(job_id,id)).fetchone()
  if not j:raise Fault(404,"Задача не найдена")
  if j["status"]!="running":raise Fault(409,"Задача уже завершена или просрочена")
  status="verify" if success else "failed"
  c.execute("UPDATE jobs SET status=?,updated=?,detail=? WHERE id=?",(status,self.clock(),detail[:300],job_id))
  if not success:c.execute("UPDATE incidents SET human=1,note='Агент не смог исправить: требуется человек' WHERE id=?",(j["incident_id"],))
  self._log(c,"agent","recovery_result",id,status+": "+detail[:200])
 def result(self,id,token,job_id,success,detail):
  with self.tx() as c:
   self.authorize(id,token)
   self._result(c,id,job_id,success,detail)
 def approve(self,inc_id,actor="admin"):
  with self.tx() as c:
   self._expire(c); i=c.execute("SELECT * FROM incidents WHERE id=? AND resolved IS NULL",(inc_id,)).fetchone()
   if not i:raise Fault(404,"Активный инцидент не найден")
   d=self._device(c,i["device_id"])
   if i["kind"]!="cache" or i["human"]:raise Fault(409,"Исправление не разрешено, нужна ручная проверка")
   if not self._fresh(d) or not d["enabled"]:raise Fault(409,"Агент не готов к согласованному исправлению")
   if self._loan(c,d["id"]):raise Fault(409,"Ноутбук выдан: сначала верните его")
   if self._command_active(c,d["id"]) or self._job(c,d["id"]) or software.installing(c,d["id"]):raise Fault(409,"Уже есть активная задача")
   j=uuid.uuid4().hex; now=self.clock()
   c.execute("INSERT INTO jobs(id,incident_id,device_id,action,status,created,deadline,updated) VALUES(?,?,?,?,?,?,?,?)",(j,inc_id,d["id"],ACTION,"queued",now,now+JOB_TTL,now))
   self._log(c,actor,"recovery_approved",d["id"],ACTION)
   return j
 def escalate(self,inc_id,actor="admin"):
  with self.tx() as c:
   i=c.execute("SELECT * FROM incidents WHERE id=? AND resolved IS NULL",(inc_id,)).fetchone()
   if not i:raise Fault(404,"Активный инцидент не найден")
   # Cannot honestly promise cancellation after an agent has already claimed a job.
   active=self._job(c,i["device_id"])
   if active and active["status"] in ("running","verify"):raise Fault(409,"Дождитесь результата или тайм-аута запущенной операции")
   c.execute("UPDATE jobs SET status='cancelled',updated=?,detail='Передано человеку' WHERE incident_id=? AND status='queued'",(self.clock(),inc_id))
   c.execute("UPDATE incidents SET human=1,note='Передано ответственному специалисту' WHERE id=?",(inc_id,))
   self._log(c,actor,"escalated",i["device_id"],KINDS[i["kind"]][0])
 def checkout(self,id,borrower,actor="admin",manual_confirmed=False):
  with self.tx() as c:
   d=self._device(c,id); self._expire(c)
   if self._loan(c,id):raise Fault(409,"Ноутбук уже выдан")
   if self._job(c,id):raise Fault(409,"Выполняется исправление")
   if software.installing(c,id):raise Fault(409,"Идёт установка приложения")
   if self._command_active(c,id):raise Fault(409,"Выполняется команда")
   reason=self._readiness_reason(c,d)
   if reason and not manual_confirmed:raise Fault(409,"Выдача не подтверждена: "+reason+". Если ноутбук фактически выдан, отметьте ручную проверку.")
   c.execute("INSERT INTO loans(device_id,borrower,opened) VALUES(?,?,?)",(id,borrower,self.clock()))
   self._log(c,actor,"checkout_manual" if reason else "checkout",id,"Ручная проверка; "+reason if reason else "Выдача по коду")
 def return_device(self,id,actor="admin",loan_id=None):
  with self.tx() as c:
   self._device(c,id); loan=self._loan(c,id)
   if not loan or (loan_id is not None and loan_id!=loan["id"]):raise Fault(409,"Выдача изменилась. Обновите список.")
   c.execute("UPDATE loans SET returned=? WHERE id=?",(self.clock(),loan["id"]))
   self._log(c,actor,"return",id,"Возврат по коду")
 def _readiness_reason(self,c,d,loan_checked=False):
  if not loan_checked and self._loan(c,d["id"]):return "Ноутбук уже выдан"
  if self._command_active(c,d["id"]):return "Выполняется команда"
  if c.execute("SELECT 1 FROM loans l JOIN pupil_reports r ON r.loan_id=l.id WHERE l.device_id=? AND r.closed IS NULL LIMIT 1",(d["id"],)).fetchone():return "Ученик сообщил о проблеме"
  if d["paused"]:return "Мониторинг приостановлен администратором"
  if software.installing(c,d["id"]):return "Идёт установка приложения"
  if self._job(c,d["id"]):return "Выполняется согласованное исправление"
  power=self._power_state(d)
  if power=="sleep_expected":return "Ноутбук сообщил о переходе ко сну; свежих измерений нет"
  if power=="waking":return "Ожидается новый замер после пробуждения"
  if d["last_seen"] is None and d["power_at"] is None:return "Агент ещё не передавал телеметрию"
  if not self._fresh(d):return "Нет свежего сигнала"
  if d["cache_ok"]!=1:return "Ошибка служебного кеша"
  if d["disk"] is None or d["disk"]>=95:return "Мало места на диске или измерение недоступно"
  if d["disk_health"] in ("warning","unhealthy"):return "SMART: состояние диска требует проверки"
  if d["ram"] is None or d["ram"]>=95:return "Высокая загрузка памяти или измерение недоступно"
  if d["battery"] is not None and d["battery"]<30:return "Заряд ниже базового порога 30%"
  active=c.execute("SELECT kind FROM incidents WHERE device_id=? AND resolved IS NULL AND kind!='windows' ORDER BY opened,id",(d["id"],)).fetchall()
  if active:return "; ".join(KINDS[x["kind"]][0] for x in active)
  return None
 def _state(self,d,loan,reason):
  if d["paused"]:return "paused"
  power=self._power_state(d)
  if power:return power
  if d["last_seen"] is None and d["power_at"] is None:return "unknown"
  if not self._fresh(d):return "offline"
  if loan:return "issued"
  return "attention" if reason else "ready"
 def _public(self,c,d):
  loan=self._loan(c,d["id"]); reason=self._readiness_reason(c,d,loan_checked=True) if not loan else "Ноутбук уже выдан"
  state=self._state(d,loan,reason); fresh=self._fresh(d)
  return {k:d[k] for k in ("id","label","room","kind","last_seen")} | {
   "paused":bool(d["paused"]),"control_at":d["control_at"],"paired_at":d["paired_at"],
   "pair_pending":bool(c.execute("SELECT 1 FROM enrollment WHERE device_id=? AND expires>?",(d["id"],self.clock())).fetchone()),
   "agent_version":d["agent_version"],"events_at":d["events_at"],"checked_at":d["checked_at"],
   "windows_version":d["windows_version"],"uptime":d["uptime"] if fresh else None,
   "temperature":d["temperature"] if fresh else None,"disk_health":d["disk_health"],
   "network":bool(d["network"]) if fresh and d["network"] is not None else None,
   "software":json.loads(d["software"]) if d["software"] else None,"software_at":d["software_at"],
   "connected":bool(d["token_hash"]),"system_events":json.loads(d["system_events"]) if d["system_events"] else None,
   "checking":bool(d["diagnostic_id"] and self.clock()-d["diagnostic_at"]<60),
   "check_timeout":bool(d["diagnostic_id"] and self.clock()-d["diagnostic_at"]>=60),
   "state":state,"fresh":fresh,"issued":bool(loan),"readiness_reason":reason,"power_hint":d["power_hint"],"power_at":d["power_at"],
   "last_battery":d["battery"] if d["last_seen"] is not None else None,
   "last_charging":bool(d["charging"]) if d["last_seen"] is not None and d["charging"] is not None else None,"cpu":d["cpu"] if fresh else None,
   **{k:d[k] if fresh else None for k in ("ram_total","ram_available","disk_total","disk_free")},
   "ram":d["ram"] if fresh else None,"disk":d["disk"] if fresh else None,"battery":d["battery"] if fresh else None,
   "charging":bool(d["charging"]) if fresh and d["charging"] is not None else None,"enabled":bool(d["enabled"]),
   "cache_ok":bool(d["cache_ok"]) if fresh and d["cache_ok"] is not None else None,"sim_mode":d["sim_mode"] if d["kind"]=="sim" else None}
 def _inc_public(self,c,i):
  d=self._device(c,i["device_id"])
  j=c.execute("SELECT * FROM jobs WHERE incident_id=? ORDER BY created DESC LIMIT 1",(i["id"],)).fetchone()
  return dict(i)|{"title":KINDS[i["kind"]][0],"diagnosis":KINDS[i["kind"]][1],"room":d["room"],"device_kind":d["kind"],
   "proposed_action":"Пересоздать только собственный служебный кеш LabWatch" if i["kind"]=="cache" else None,
   "can_approve":i["resolved"] is None and not i["human"] and i["kind"]=="cache" and self._fresh(d) and bool(d["enabled"]) and not self._loan(c,d["id"]) and not self._command_active(c,d["id"]) and not self._job(c,d["id"]) and not software.installing(c,d["id"]),
   "job":dict(j) if j else None}
 def snapshot(self):
  with self.tx() as c:
   self._expire(c)
   devices=c.execute("SELECT * FROM devices WHERE retired_at IS NULL ORDER BY id").fetchall()
   offline={r[0] for r in c.execute("SELECT device_id FROM incidents WHERE kind='offline' AND resolved IS NULL")}
   for d in devices:
    if d["id"] not in offline and self._missing(d):self._open(c,d["id"],"offline")
   dev=[self._public(c,d) for d in devices]
   inc=[self._inc_public(c,i) for i in c.execute("SELECT * FROM incidents WHERE device_id IN (SELECT id FROM devices WHERE retired_at IS NULL) AND resolved IS NULL ORDER BY opened DESC,id DESC")]
   inc += [self._inc_public(c,i) for i in c.execute("SELECT * FROM incidents WHERE device_id IN (SELECT id FROM devices WHERE retired_at IS NULL) AND resolved IS NOT NULL ORDER BY opened DESC,id DESC LIMIT 300")]
   loans=[dict(l) for l in c.execute("SELECT * FROM loans WHERE returned IS NULL ORDER BY opened DESC,id DESC")]
   loans += [dict(l) for l in c.execute("SELECT * FROM loans WHERE device_id IN (SELECT id FROM devices WHERE retired_at IS NULL) AND returned IS NOT NULL ORDER BY opened DESC,id DESC LIMIT 300")]
   audit=[dict(a) for a in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT 300")]
   return {"devices":dev,"incidents":inc,"loans":loans,"audit":audit,"now":self.clock(),
    "counts":{"total":len(dev),"ready":sum(d["state"]=="ready" for d in dev),"issued":sum(d["issued"] for d in dev),"incidents":sum(i["resolved"] is None for i in inc)}}
 def readiness(self,room,required,battery):
  snap=self.snapshot(); devices=[d for d in snap["devices"] if d["room"]==room]
  ready=[]; excluded=[]
  for d in devices:
   reason=d["readiness_reason"]
   if not reason and battery>0 and (d["battery"] is None or d["battery"]<battery):
    reason="Заряд не подтверждён" if d["battery"] is None else f"Заряд ниже {battery}%"
   if reason:excluded.append({"id":d["id"],"reason":reason})
   else:ready.append(d["id"])
  deficit=max(0,required-len(ready))
  reserves=[d["id"] for d in snap["devices"] if d["room"]!=room and d["state"]=="ready" and (battery==0 or (d["battery"] is not None and d["battery"]>=battery))]
  return {"room":room,"required":required,"confirmed":len(ready),"deficit":deficit,"ready":ready,"excluded":excluded,"other_room_candidates":reserves,"at":snap["now"]}
 def seed_demo(self):
  with self.tx() as c:
   if c.execute("SELECT 1 FROM devices WHERE kind='sim'").fetchone():return
   if c.execute("SELECT 1 FROM devices WHERE id LIKE 'LAP-%'").fetchone():raise Fault(409,"Демо-ID уже используются")
   for k in range(1,7):
    id=f"LAP-{k:02d}";mode="offline" if k==4 else "cache" if k==5 else "normal"
    c.execute("INSERT INTO devices(id,label,room,kind,created,sim_mode,enabled) VALUES(?,?,?,?,?,?,1)",(id,id,"Кабинет A","sim",self.clock(),mode))
    s=self._sim_sample(id,mode if mode!="offline" else "normal");self._ingest(c,id,s,False)
    if mode=="offline":
     c.execute("UPDATE devices SET last_seen=? WHERE id=?",(self.clock()-45,id));self._open(c,id,"offline")
   c.execute("INSERT INTO loans(device_id,borrower,opened) VALUES('LAP-03','DEMO-01',?)",(self.clock(),))
   self._log(c,"system","demo_seeded",None,"6 симулированных устройств, учебная выдача")
 def _sim_sample(self,id,mode):
  n=int(id.split("-")[-1]); vals=[(24,58,34,96),(31,46,41,88),(36,62,48,72),(20,38,28,83),(87,92,86,67),(28,49,37,76)]
  cpu,ram,disk,bat=vals[(n-1)%6]
  if mode=="normal" and n==5:cpu,ram,disk=27,50,42
  if mode=="load":cpu=97
  if mode=="low_disk":disk=98
  if mode=="low_battery":bat=15
  return {"sample_id":uuid.uuid4().hex,"cpu":cpu,"ram":ram,"disk":disk,"battery":bat,"charging":False,"cache_ok":mode!="cache","remediation_enabled":True}
 def set_sim(self,id,mode,actor="admin"):
  with self.tx() as c:
   d=self._device(c,id)
   if d["kind"]!="sim":raise Fault(403,"Только симулятор")
   if self._job(c,id):raise Fault(409,"Дождитесь завершения тестовой операции")
   c.execute("UPDATE devices SET sim_mode=? WHERE id=?",(mode,id));self._log(c,actor,"simulation",id,mode)
   if mode=="sleep":self._power_notice(c,id,uuid.uuid4().hex,"suspending")
   elif mode=="wake":self._power_notice(c,id,uuid.uuid4().hex,"resumed")
   elif mode=="offline":c.execute("UPDATE devices SET power_hint=NULL,power_at=NULL WHERE id=?",(id,))
   else:self._ingest(c,id,self._sim_sample(id,mode),False)
 def tick(self,demo):
  with self.tx() as c:
   self._expire(c);now=self.clock()
   if demo:
    for d in c.execute("SELECT * FROM devices WHERE kind='sim'").fetchall():
     if d["sim_mode"] in ("offline","sleep"):continue
     if d["sim_mode"]=="wake":
      if d["power_at"] is not None and now-d["power_at"]>=3:
       c.execute("UPDATE devices SET sim_mode='normal' WHERE id=?",(d["id"],));self._ingest(c,d["id"],self._sim_sample(d["id"],"normal"),False)
      continue
     if d["last_seen"] is None or now-d["last_seen"]>=10:
      j=self._job(c,d["id"])
      if j and j["status"]=="queued":
       job=self._claim(c,d["id"])
       if job:
        c.execute("UPDATE devices SET sim_mode='normal' WHERE id=?",(d["id"],))
        self._result(c,d["id"],job["id"],True,"Симуляция: кеш восстановлен")
        self._ingest(c,d["id"],self._sim_sample(d["id"],"normal"),False);continue
      self._ingest(c,d["id"],self._sim_sample(d["id"],d["sim_mode"]),False)
   missing=c.execute("""SELECT id,last_seen,paused,power_at,power_hint FROM devices d
    WHERE retired_at IS NULL AND paused=0 AND NOT EXISTS
    (SELECT 1 FROM incidents i WHERE i.device_id=d.id AND i.kind='offline' AND i.resolved IS NULL)""").fetchall()
   for d in missing:
    if self._missing(d):self._open(c,d["id"],"offline")
 def prune(self):
  now=self.clock()
  with self.tx() as c:
   c.execute("DELETE FROM enrollment WHERE expires<=?",(now,))
   software.expire(c,now)
   materials.clean(c,now)
   c.execute("DELETE FROM conversations WHERE updated<=?",(now-7*86400,))
   # Existing installations retain the original seven-day retention for old posts.
   if c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='team_messages'").fetchone():
    c.execute("DELETE FROM team_messages WHERE at<?",(now-7*86400,))
   # samples is only a replay ledger keyed by sample_id; the metrics live on the
   # device row. One day is far beyond the 45-second freshness window.
   c.execute("DELETE FROM samples WHERE at<?",(now-86400,))
   c.execute("DELETE FROM power_events WHERE at<?",(now-7*86400,))
   c.execute("DELETE FROM commands WHERE updated<?",(now-COMMAND_RETENTION,))
   c.execute("DELETE FROM audit WHERE at<?",(now-180*86400,))
