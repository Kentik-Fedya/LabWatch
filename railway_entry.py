"""One-worker Railway pilot. TLS terminates at the Railway HTTPS edge."""
import os
import re
from pathlib import Path
from labwatch.ai import AIConfig
from labwatch.store import Store, digest
from labwatch.app import create_app

def env_ai(env):
    key = env.get("SANDBASE_API_KEY", "")
    if not key:
        return None
    return AIConfig("SandBase", "https://api.sandbase.ai/v1",
                    env.get("SANDBASE_MODEL", "deepseek/deepseek-v4-flash"), key)

def data_dir(env):
    if env.get("RAILWAY_PROJECT_ID") and not env.get("RAILWAY_VOLUME_MOUNT_PATH"):
        raise ValueError("Attach a persistent Railway volume at /data before deploying.")
    return Path(env.get("RAILWAY_VOLUME_MOUNT_PATH") or env.get("LABWATCH_DATA_DIR", "data"))

def configure_admin(db, env):
    key = env.get("LABWATCH_ADMIN_KEY", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", key):
        raise ValueError("Set LABWATCH_ADMIN_KEY to a random URL-safe secret of 40–100 characters.")
    if len(set(key)) < 14:
        raise ValueError("LABWATCH_ADMIN_KEY must be a strong random secret.")
    if key == env.get("SANDBASE_API_KEY"):
        raise ValueError("Administrator and AI keys must differ.")
    store = Store(db)
    try:
        with store.tx() as c:
            old = c.execute("SELECT token_hash, active FROM staff WHERE id='railway-admin'").fetchone()
            if old and old["token_hash"] == digest(key) and old["active"]:
                return
            c.execute("INSERT INTO staff(id,role,token_hash,active) VALUES('railway-admin','admin',?,1) "
                      "ON CONFLICT(id) DO UPDATE SET role='admin',token_hash=excluded.token_hash,active=1",
                      (digest(key),))
            store._log(c, "server-admin", "staff_issued", None, "railway-admin / admin (environment)")
    finally:
        store.close()

def snapshot_before_upgrade(db):
    """A failed copy/check must prevent opening the old database for migration."""
    import sqlite3, tempfile
    from contextlib import closing
    dest=db.with_name("pilot.before-0.9.1.sqlite3")
    if not db.is_file() or dest.exists():
        return
    fd,tmp=tempfile.mkstemp(dir=db.parent,prefix=".snapshot-")
    os.close(fd)
    try:
        with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True)) as src, closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
            if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                raise RuntimeError("Invalid backup")
        os.replace(tmp,dest)
        print("LabWatch pre-0.9.1 SQLite snapshot verified",flush=True)
    finally:
        Path(tmp).unlink(missing_ok=True)

def build(env=os.environ):
    path = data_dir(env)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = path / "pilot.sqlite3"
    try:
        cfg = env_ai(env)
    except (ValueError,TypeError):
        print("SandBase configuration invalid; local diagnostics remain available.",flush=True)
        cfg = None
    snapshot_before_upgrade(db)
    configure_admin(db, env)
    return create_app(db, None, demo=False, surface="cloud", ai_config=cfg,settings_master=env["LABWATCH_ADMIN_KEY"])

def main():
    import uvicorn
    try:
        path = data_dir(os.environ)
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Docker starts as root only to set the mounted directory owner; the app runs as uid 10001.
        if os.name == "posix" and os.getuid() == 0:
            os.chown(path, 10001, 10001)
            os.chmod(path, 0o700)
            os.setgroups([])
            os.setgid(10001)
            os.setuid(10001)
        app = build()
        cutoff=os.environ.get("LABWATCH_RETIRE_BEFORE_UTC","")
        if cutoff:
            from datetime import datetime,timezone
            try:
                instant=datetime.strptime(cutoff,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                result=app.state.store.retire_before(instant.timestamp())
                if result is not None:
                    print("LabWatch fleet: removed=%d skipped=%d active=%d"%result,flush=True)
            except ValueError:
                print("LabWatch fleet: invalid cutoff, no devices removed",flush=True)
        students=os.environ.get("LABWATCH_RETIRE_STUDENTS_UTC","")
        if students:
            from datetime import datetime,timezone
            from labwatch.accounts import retire_students
            try:
                instant=datetime.strptime(students,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                result=retire_students(app.state.store,instant.timestamp())
                if result is not None:
                    print("LabWatch students: removed=%d skipped=%d active=%d curators=%d"%result,flush=True)
            except ValueError:
                print("LabWatch students: invalid cutoff",flush=True)
        port = int(os.environ.get("PORT", "8080"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid PORT")
    except ValueError as exc:
        # Only known configuration validation messages; never print values.
        safe = str(exc)
        if safe.startswith(("Attach a persistent Railway volume","Set LABWATCH_ADMIN_KEY","LABWATCH_ADMIN_KEY must be","Administrator and AI keys","Invalid PORT")):
            raise SystemExit("LabWatch startup: "+safe) from None
        raise SystemExit("LabWatch startup: invalid PORT or configuration.") from None
    except OSError:
        raise SystemExit("LabWatch startup: persistent storage is inaccessible. Check /data volume mount and permissions.") from None
    uvicorn.run(app, host="0.0.0.0", port=port, workers=1, proxy_headers=False,
                access_log=False, limit_concurrency=100, timeout_keep_alive=5)

if __name__ == "__main__":
    main()
