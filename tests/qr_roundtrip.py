"""Decode the actual exported stickers, using independent SVG and QR engines.
Linux QA only. Needs librsvg, libcairo and libzbar. No cameras or network.
"""
import ctypes as C
from pathlib import Path
import sys
import secrets
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from railway_entry import build
from labwatch.panel import ORIGIN
from fastapi.testclient import TestClient

P,I,S=C.c_void_p,C.c_int,C.c_char_p
D=C.c_double
def bind(lib,name,result,*args):
    f=getattr(lib,name)
    f.argtypes=args
    f.restype=result
    return f

def decode(svg,size):
    from PIL import Image
    cairo=C.CDLL("libcairo.so.2")
    rs=C.CDLL("librsvg-2.so.2")
    zb=C.CDLL("libzbar.so.0")
    doc=bind(rs,'rsvg_handle_new_from_data',P,S,C.c_size_t,P)(svg,len(svg),None)
    assert doc
    surface=bind(cairo,'cairo_image_surface_create',P,I,I,I)(0,size,size)
    ctx=bind(cairo,'cairo_create',P,P)(surface)
    bind(cairo,'cairo_set_source_rgb',None,P,D,D,D)(ctx,1,1,1)
    bind(cairo,'cairo_paint',None,P)(ctx)
    box=(D*4)(0,0,size,size)
    assert bind(rs,'rsvg_handle_render_document',I,P,P,P,P)(doc,ctx,box,None)
    bind(cairo,'cairo_surface_flush',None,P)(surface)
    ptr=bind(cairo,'cairo_image_surface_get_data',P,P)(surface)
    raw=C.string_at(ptr,4*size*size)
    bind(cairo,'cairo_destroy',None,P)(ctx)
    bind(cairo,'cairo_surface_destroy',None,P)(surface)
    bind(rs,'g_object_unref',None,P)(doc)
    pixels=Image.frombytes("RGBA",(size,size),raw,"raw","BGRA").convert('L').tobytes()
    scan=bind(zb,'zbar_image_scanner_create',P)()
    frame=bind(zb,'zbar_image_create',P)()
    try:
        bind(zb,'zbar_image_set_format',None,P,C.c_ulong)(frame,int.from_bytes(b'Y800','little'))
        bind(zb,'zbar_image_set_size',None,P,I,I)(frame,size,size)
        bind(zb,'zbar_image_set_data',None,P,S,C.c_ulong,P)(frame,pixels,len(pixels),None)
        n=bind(zb,'zbar_scan_image',I,P,P)(scan,frame)
        if n!=1:return None
        sym=bind(zb,'zbar_image_first_symbol',P,P)(frame)
        assert sym
        return bind(zb,'zbar_symbol_get_data',S,P)(sym).decode()
    finally:
        bind(zb,'zbar_image_destroy',None,P)(frame)
        bind(zb,'zbar_image_scanner_destroy',None,P)(scan)

def check():
    with tempfile.TemporaryDirectory() as tmp:
        admin=secrets.token_urlsafe(36)
        app=build(dict(LABWATCH_ADMIN_KEY=admin,LABWATCH_DATA_DIR=tmp))
        with TestClient(app,base_url=ORIGIN) as c:
            headers={"Authorization":"Bearer "+admin}
            u=c.post('/api/accounts',json=dict(role="student",username="QA01"),headers=headers).json()["key"]
            student={"Authorization":"Bearer "+u}
            seen=set()
            for i in range(42):
                name=f"PC-{i+1:02}"
                c.post('/api/devices',json=dict(id=name,label=name,room='A'),headers=headers).raise_for_status()
                svg=c.get('/api/label/'+name,headers=headers)
                svg.raise_for_status()
                url=decode(svg.content,480)
                assert url and url.startswith(ORIGIN+'/#take=') and url not in seen,(name,url)
                assert decode(svg.content,240)==url,name
                seen.add(url)
                res=c.post('/api/student/scan',headers=student,json={'code':url.split('=')[-1]})
                assert res.json()=={'device_id':name},name
            print('PASS 42 unique SVG, 84 decodes (240/480 px), 42 matching server responses')

if __name__=='__main__':check()
