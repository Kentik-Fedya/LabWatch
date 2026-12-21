#!/usr/bin/env python3
"""One-command install + start. Installs only in a local virtual environment."""
import hashlib, os, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def main():
 if sys.version_info<(3,11):
  raise SystemExit("Install Python 3.11 or newer from python.org, then run this command again.")
 args=sys.argv[1:]
 mode=args.pop(0) if args and args[0] in ("server","agent","test") else "server"
 env=ROOT/(".venv-agent" if mode=="agent" else ".venv")
 py=env/("Scripts/python.exe" if os.name=="nt" else "bin/python")
 req=ROOT/({"agent":"requirements-agent.txt","test":"requirements-test.txt"}.get(mode,"requirements.txt"))
 fingerprint=hashlib.sha256(req.read_bytes()+(ROOT/"requirements.txt").read_bytes() if mode=="test" else req.read_bytes()).hexdigest()
 marker=env/(".requirements-"+mode)
 if not py.exists():
  print("Creating a local Python environment...",flush=True)
  subprocess.run([sys.executable,"-m","venv",str(env)],check=True,cwd=ROOT)
 if not marker.exists() or marker.read_text().strip()!=fingerprint:
  print("Installing dependencies into "+env.name+" (first launch requires Internet)...",flush=True)
  subprocess.run([str(py),"-m","pip","install","--disable-pip-version-check","-r",str(req)],check=True,cwd=ROOT)
  marker.write_text(fingerprint,encoding="utf-8")
 command=[str(py),"-m","unittest","discover","-s","tests","-v"] if mode=="test" else [str(py),str(ROOT/("agent.py" if mode=="agent" else "run.py"))]
 try:return subprocess.call(command+args,cwd=ROOT)
 except KeyboardInterrupt:return 130
if __name__=="__main__":
 try:sys.exit(main())
 except subprocess.CalledProcessError:
  print("Initialization failed. Check Python, network access to PyPI, and the preceding error. No system services were changed.",file=sys.stderr)
  sys.exit(1)
