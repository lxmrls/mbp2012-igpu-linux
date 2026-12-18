"""Exercise EGL on one DRM render node without an X11 or Wayland surface."""
import os,sys,ctypes as C
from pathlib import Path
P,I,U,F=C.c_void_p,C.c_int,C.c_uint,C.c_float
def api(lib,name,ret,*args):
    f=getattr(lib,name)
    f.restype=ret
    f.argtypes=args
    return f
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
check(sys.argv[1:] in (['intel'],['nvidia']),'specify intel or nvidia')
intel=sys.argv[1]=='intel'
pci='0000:00:02.0' if intel else '0000:01:00.0'
node=Path('/dev/dri/by-path/pci-'+pci+'-render').resolve(strict=True)
check((Path('/sys/class/drm')/node.name/'device').resolve().name==pci,'device mismatch')
gbm,egl,gl=[C.CDLL(x) for x in ('libgbm.so.1','libEGL.so.1','libGLESv2.so.2')]
fd=os.open(node,os.O_RDWR)
device=api(gbm,'gbm_create_device',P,I)(fd)
check(device,'GBM')
d=api(egl,'eglGetPlatformDisplay',P,U,P,P)(0x31D7,device,None)
check(d and api(egl,'eglInitialize',U,P,P,P)(d,None,None),'EGL initialization')
attrs=(I*7)(0x3040,4,0x3033,0,0x3024,8,0x3038)
config=P()
n=I()
check(api(egl,'eglChooseConfig',U,P,P,P,I,P)(d,attrs,C.byref(config),1,C.byref(n)) and n.value,'config')
ctx=api(egl,'eglCreateContext',P,P,P,P,P)(d,config,None,(I*3)(0x3098,2,0x3038))
current=api(egl,'eglMakeCurrent',U,P,P,P,P)
check(ctx and current(d,None,None,ctx),'context')
renderer=api(gl,'glGetString',C.c_char_p,U)(0x1F01).decode()
print(node,renderer,flush=True)
check(('HD Graphics 4000' if intel else 'NVE7') in renderer,'unexpected renderer')
for target,kind in [(0x8D40,'Framebuffer'),(0x8D41,'Renderbuffer')]:
    obj=U()
    api(gl,'glGen'+kind+'s',None,I,P)(1,C.byref(obj))
    api(gl,'glBind'+kind,None,U,U)(target,obj)
api(gl,'glRenderbufferStorage',None,U,U,I,I)(0x8D41,0x8056,128,128)
api(gl,'glFramebufferRenderbuffer',None,U,U,U,U)(0x8D40,0x8CE0,0x8D41,obj)
check(api(gl,'glCheckFramebufferStatus',U,U)(0x8D40)==0x8CD5,'framebuffer')
clearcolor=api(gl,'glClearColor',None,F,F,F,F)
clear=api(gl,'glClear',None,U)
read=api(gl,'glReadPixels',None,I,I,I,I,U,U,P)
pixel=(C.c_ubyte*4)()
for i in range(64):
    color=[i>>b&1 for b in range(3)]+[1]
    clearcolor(*color)
    clear(0x4000)
    read(i,i,1,1,0x1908,0x1401,pixel)
    check(list(pixel)==[255*v for v in color],'bad readback')
api(gl,'glFinish',None)()
check(current(d,None,None,None),'release')
check(api(egl,'eglDestroyContext',U,P,P)(d,ctx),'destroy')
check(api(egl,'eglTerminate',U,P)(d),'terminate')
api(gbm,'gbm_device_destroy',None,P)(device)
os.close(fd)
print('64 verified offscreen clear/readback cycles')
