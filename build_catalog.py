"""Read only package identities from Microsoft's public WinGet index at build time."""
import contextlib, io, json, pathlib, re, sqlite3, tempfile, urllib.request, zipfile

def extract(file):
    with contextlib.closing(sqlite3.connect(file.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables={s.lower() for s, in db.execute("select name from sqlite_master where type='table'")}
        for table in ("manifest","manifests","packages"):
            if table not in tables:continue
            columns={x[1].lower() for x in db.execute("pragma table_info("+table+")")}
            if not {"id","name"}<=columns:continue
            if db.execute("SELECT typeof(id) FROM "+table+" LIMIT 1").fetchone()==("text",):
                sql="SELECT DISTINCT id,name FROM "+table
            elif {"ids","names"}<=tables:
                sql="SELECT DISTINCT i.id,n.name FROM "+table+" m JOIN ids i ON i.rowid=m.id JOIN names n ON n.rowid=m.name"
            else:continue
            data=sorted({(i,n) for i,n in db.execute(sql+" LIMIT 150000")
                         if isinstance(i,str) and isinstance(n,str) and 1<=len(n)<=100 and n.isprintable()
                         and len(i)<=60 and re.fullmatch(r"[A-Za-z0-9][\w+-]*(?:\.[A-Za-z0-9][\w+-]*)+",i,re.ASCII)})
            if data:return data
        raise ValueError("unknown schema "+str(sorted(tables)[:18]))

def load(source):
    url='https://cdn.winget.microsoft.com/cache/'+source+'.msix'
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a):return None
    with urllib.request.build_opener(NoRedirect).open(url,timeout=18) as res:
        blob=res.read(32*1024*1024+1)
        if len(blob)>32*1024*1024:raise ValueError('archive too large')
    with zipfile.ZipFile(io.BytesIO(blob)) as z, tempfile.TemporaryDirectory() as temp:
        info=next(f for f in z.infolist() if f.filename.lower().endswith('index.db'))
        if info.file_size>256*1024*1024:raise ValueError('index too large')
        db=pathlib.Path(temp)/'index.db'
        db.write_bytes(z.read(info))
        rows=extract(db)
        if len(rows)<1000 or not any(i=="Discord.Discord" for i,n in rows):raise ValueError('incomplete index')
        return rows

if __name__=='__main__':
    rows=[]
    for source in ('source2','source'):
        try:
            rows=load(source)
            print("WinGet index",source,len(rows),"names verified")
            break
        except Exception as e:print("WinGet index",source,type(e).__name__,str(e)[:160])
    pathlib.Path("winget.json").write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
