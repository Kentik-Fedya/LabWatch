"""Offline discovery only. No network calls with the user's search text."""
from pathlib import Path
from functools import lru_cache
import json, re

# Shortcuts are also usable during a publisher outage.
SHORTCUTS={
 "Discord.Discord":"Discord|дискорд",
 "Mozilla.Firefox":"Firefox|Mozilla Firefox|фаерфокс|файрфокс",
 "Google.Chrome":"Google Chrome|Chrome|гугл хром|хром",
 "Microsoft.PowerToys":"PowerToys|Microsoft PowerToys",
 "VideoLAN.VLC":"VLC media player|vlc|влс",
 "Git.Git":"Git|гит","7zip.7zip":"7-Zip|7zip|7 zip",
 "Python.Python.3.13":"Python 3.13|python|питон|пайтон",
 "GIMP.GIMP":"GIMP|гимп","Inkscape.Inkscape":"Inkscape|инкскейп",
 "TheDocumentFoundation.LibreOffice":"LibreOffice|libre office|либреофис",
 "KDE.Krita":"Krita|крита","Audacity.Audacity":"Audacity|аудасити",
 "OBSProject.OBSStudio":"OBS Studio|obs|обс","Zoom.Zoom":"Zoom|зум",
 "OpenJS.NodeJS.LTS":"Node.js LTS|nodejs|node.js",
 "BlenderFoundation.Blender":"Blender|блендер",
 "Microsoft.VisualStudioCode":"Visual Studio Code|VS Code|vscode",
}
def norm(s):
    return ' '.join(s.casefold().split())

@lru_cache(maxsize=1)
def index():
    path=Path(__file__).with_name('winget.json')
    rows=json.loads(path.read_text('utf-8')) if path.exists() else []
    names={}
    for i,title in rows:
        if not re.fullmatch(r"[A-Za-z0-9][\w+-]*(?:\.[A-Za-z0-9][\w+-]*)+",i,re.ASCII) or len(i)>60:continue
        names.setdefault(i,set()).add(title)
    for i,aliases in SHORTCUTS.items():names.setdefault(i,set()).update(aliases.split('|'))
    direct={norm(i):i for i in names}
    for i,aliases in SHORTCUTS.items():
        for a in aliases.split('|'):direct[norm(a)]=i
    titles={}
    for i,values in names.items():
        for title in values:titles.setdefault(norm(title),set()).add(i)
    return direct,titles

def find(text):
    q=norm(text)
    direct,titles=index()
    if q in direct:return direct[q],[direct[q]]
    if q in titles:
        ids=sorted(titles[q])
        return ids[0] if len(ids)==1 else None,ids[:5]
    if len(q)<3:return None,[]
    matches={i for name,ids in titles.items() if q in name for i in ids}
    matches.update(i for name,i in direct.items() if q in name)
    return None,sorted(matches,key=lambda i:(len(i),i))[:5]
