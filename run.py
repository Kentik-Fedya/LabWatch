#!/usr/bin/env python3
"""Start a LOCAL pilot; --no-demo creates a separate real-device database."""
import argparse, os, sys, secrets, webbrowser, threading, ipaddress
from pathlib import Path
def main():
 p=argparse.ArgumentParser(description="LabWatch local pilot")
 p.add_argument("--no-demo",action="store_true",help="real-device database; staff-only panel")
 p.add_argument("--agent-gateway",action="store_true",help="agent-only HTTPS listener; uses the real-device database")
 staff_ops=p.add_mutually_exclusive_group()
 staff_ops.add_argument("--create-staff",metavar="ID")
 staff_ops.add_argument("--rotate-staff",metavar="ID")
 staff_ops.add_argument("--revoke-staff",metavar="ID")
 staff_ops.add_argument("--list-staff",action="store_true")
 staff_ops.add_argument("--rotate-device",metavar="ID")
 staff_ops.add_argument("--show-admin-key",action="store_true",help="display local bootstrap key and exit")
 p.add_argument("--role",choices=("curator","admin"),default="curator")
 p.add_argument("--port",type=int,default=8000)
 p.add_argument("--host",default="127.0.0.1")
 p.add_argument("--tls-cert");p.add_argument("--tls-key")
 p.add_argument("--no-browser",action="store_true")
 ai_options=p.add_mutually_exclusive_group()
 ai_options.add_argument("--configure-ai",action="store_true",help="choose external AI provider, model and secret key interactively")
 ai_options.add_argument("--no-ai",action="store_true",help="ignore saved AI config for this run")
 ai_options.add_argument("--forget-ai",action="store_true",help="delete saved AI config and start without AI")
 p.add_argument("--data-dir",type=Path,default=Path(__file__).parent/"data")
 a=p.parse_args()
 try:loopback=ipaddress.ip_address(a.host).is_loopback
 except ValueError:loopback=a.host=="localhost"
 if a.agent_gateway and (not a.no_demo or not a.tls_cert or not a.tls_key):p.error("Agent gateway requires --no-demo and TLS")
 if not a.no_demo and not loopback:p.error("Demo combined surface may bind only to loopback")
 if not loopback and not (a.tls_cert and a.tls_key):
  p.error("Non-loopback binding requires both TLS certificate and key. Do not expose this pilot to the public Internet.")
 if bool(a.tls_cert)!=bool(a.tls_key):p.error("Provide both TLS certificate and key")
 if not 1<=a.port<=65535:p.error("Invalid port")
 a.data_dir.mkdir(parents=True,exist_ok=True)
 try:os.chmod(a.data_dir,0o700)
 except OSError:pass
 from labwatch.store import Store, Fault
 demo=not a.no_demo
 db_path=a.data_dir/("demo.sqlite3" if demo else "pilot.sqlite3")
 staff_command=any((a.create_staff,a.rotate_staff,a.revoke_staff,a.list_staff,a.rotate_device,a.show_admin_key))
 if a.agent_gateway and (staff_command or a.configure_ai or a.forget_ai):p.error("Gateway cannot manage staff or AI settings")
 if a.agent_gateway:
  from labwatch.app import create_app
  import uvicorn
  app=create_app(db_path,None,demo=False,background=False,surface="agent")
  print("LabWatch 0.6 — HTTPS agent gateway; no admin interface",flush=True)
  uvicorn.run(app,host=a.host,port=a.port,ssl_certfile=a.tls_cert,ssl_keyfile=a.tls_key,access_log=False,limit_concurrency=100,timeout_keep_alive=5)
  return
 if staff_command and not a.show_admin_key:
  store=Store(db_path)
  try:
   if a.create_staff or a.rotate_staff:
    identity=a.create_staff or a.rotate_staff
    secret=store.issue_staff(identity,a.role,rotate=bool(a.rotate_staff))
    print("Сотрудник:",identity,"Роль:",a.role,"\nПерсональный ключ (сохраните в менеджере паролей):",secret)
   elif a.revoke_staff:store.revoke_staff(a.revoke_staff);print("Ключ сотрудника отозван.")
   elif a.rotate_device:print("Новый токен устройства:",store.rotate_device(a.rotate_device,"server-admin"))
   elif a.list_staff:
    for row in store.list_staff():print(row["id"],row["role"],"active" if row["active"] else "revoked")
  except Fault as e:raise SystemExit(e.detail)
  finally:store.close()
  return
 from labwatch.ai import configure, load_config
 ai_path=a.data_dir/"ai_config.json"
 ai_config=None
 try:
  if a.forget_ai:
   ai_path.unlink(missing_ok=True)
   print("Сохранённая конфигурация ИИ удалена.")
  elif a.configure_ai:
   ai_config=configure(ai_path)
  elif not a.no_ai:
   ai_config=load_config(ai_path)
 except (OSError,ValueError,EOFError,KeyboardInterrupt) as exc:
  # Do not log exceptions that might contain key or configuration content.
  if a.configure_ai:raise SystemExit("Настройка отменена или недействительна. Повторите --configure-ai.")
  raise SystemExit("Настройки ИИ не прочитаны. Выполните --configure-ai или --no-ai.")
 token=None
 if not demo and a.show_admin_key:p.error("Real pilot has no shared bootstrap key. Create a named curator via --no-demo --create-staff ID --role curator.")
 if demo:
  key_path=a.data_dir/"demo-admin.key"
  if key_path.is_symlink():raise SystemExit("Unsafe demo key path")
  if not key_path.exists():
   try:
    fd=os.open(key_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:f.write(secrets.token_urlsafe(36)+"\n")
   except FileExistsError:pass
  token=key_path.read_text(encoding="utf-8").strip()
  if len(token)<32:raise SystemExit("Demo key invalid.")
  try:os.chmod(key_path,0o600)
  except OSError:pass
  if a.show_admin_key:print("Local demo key:",token);return
 from labwatch.app import create_app
 import uvicorn
 app=create_app(db_path,token,demo,ai_config=ai_config,surface="combined" if demo else "staff")
 scheme="https" if a.tls_cert else "http"
 url=f"{scheme}://127.0.0.1:{a.port}"
 print("\nLabWatch 0.6 — "+("DEMO + local agent test" if demo else "real-device pilot"),flush=True)
 print("ИИ: "+(ai_config.provider+" / "+ai_config.model+" (только по кнопке)" if ai_config else "отключён"),flush=True)
 print("URL:",url,flush=True)
 if demo:print("Demo admin key:",token,flush=True)
 else:print("Staff keys only. Create: start.py --no-demo --create-staff NAME --role curator (keep private).",flush=True)
 print("Ctrl+C to stop.",flush=True)
 if not a.no_browser and loopback:threading.Timer(1.2,lambda:webbrowser.open(url)).start()
 uvicorn.run(app,host=a.host,port=a.port,ssl_certfile=a.tls_cert,ssl_keyfile=a.tls_key,access_log=False,limit_concurrency=100,timeout_keep_alive=5)
if __name__=="__main__":main()
