"""One attempt per dedicated Intel boot. Never unbind an active driver."""
import re
from pathlib import Path
def inspect(text):
    totals = re.findall(r'^Total (\d+) objects, (\d+) bytes$',text,re.M)
    if len(totals)!=1 or not text.strip().endswith('bytes'):
        raise ValueError("incomplete DMA-BUF read")
    entries = re.findall(r'^(\d+)\s+[0-9a-f]+\s+[0-9a-f]+\s+[0-9a-f]+\s+(\S+)\s+(\d+)\s+[^\n]*\n(.*?)^Total (\d+) devices attached$',text,re.M|re.S)
    if (len(entries),sum(int(e[0]) for e in entries)) != tuple(map(int,totals[0])):
        raise ValueError("object count or size mismatch")
    for size,exporter,ino,detail,count in entries:
        if exporter!='i915' or int(count) or '01:00.' in detail or 'nouveau' in detail:
            raise ValueError(f"review buffer {ino} exported by {exporter}, attachments {count}")
    return len(entries)
import os,sys,time,subprocess as sp
from pathlib import Path as P
def check(ok,msg):
 if not ok: raise RuntimeError(msg)
def read(p):return P(p).read_text().strip()
def log(msg):
 print(time.monotonic(),msg,flush=True)
 if not sys.stdout.isatty() and os.path.isfile('/proc/self/fd/1'):os.fsync(1)
def write(p,b):
 log(f'writing {p} {b!r}')
 with p.open('wb',buffering=0) as f:check(f.write(b)==len(b),'short write')
def gmux():return sp.check_output(['/usr/local/sbin/gmuxctl','status'],text=True,timeout=3)
pci=P('/sys/bus/pci/devices')
gpu=pci/'0000:01:00.0'
audio=pci/'0000:01:00.1'
port=P('/sys/kernel/debug/apple_gmux/selected_port')
data=port.with_name('selected_port_data')
def panel():
 intel=pci/'0000:00:02.0'
 check((intel/'driver').resolve().name=='i915','Intel driver')
 check(any(read(x)=='enabled' for x in intel.glob('drm/card*/card*-eDP-*/enabled')),'Intel panel')
 status=gmux(); log(status)
 check('display=IGD' in status and 'dgpu_power=on' in status and 'version=3.2.19' in status,'mux')
 check(read(port)=='0','selector')
args=set(read('/proc/cmdline').split())
check(read('/sys/class/dmi/id/product_name')=='MacBookPro10,1','model')
check({'module_blacklist=nouveau','initcall_blacklist=sysfb_init','mbp_intel_only'} <= args
      and not args.intersection({'dgpu_keep_on','nomodeset','gmux_noflip'}),'boot mode')
check(not P('/sys/module/nouveau').exists(),'Nouveau present')
check(read('/sys/class/graphics/fb0/name')=='i915drmfb','framebuffer driver')
check(not any(P('/sys/bus/platform/devices').glob('simple-framebuffer.*')),'firmware framebuffer')
check(not P('/sys/kernel/debug/vgaswitcheroo/switch').exists(),'switcheroo')
def screen():
 panel()
 check(P('/sys/class/graphics/fb0/device').resolve()==(pci/'0000:00:02.0').resolve(),'framebuffer')
 check(not P('/sys/class/graphics/fb1').exists() and not P('/sys/module/nouveau').exists(),'unexpected driver')
 log(str(inspect(P('/sys/kernel/debug/dma_buf/bufinfo').read_text()))+' Intel buffers')
def verify(p,expected):
 check(not (p/'driver').is_symlink() and read(p/'enable')=='0' and not (p/'drm').exists(),'device in use')
 id,cmd,sta=sp.check_output(['/usr/bin/setpci','-s',p.name,'0.l','COMMAND','CAP_EXP+0a.w'],text=True,timeout=2).split()
 log(f'{p.name} {id} command={cmd} status={sta}')
 check(id==('0fd510de' if p==gpu else '0e1b10de') and int(cmd,16)==expected and not int(sta,16)&0x26,'identity, command, error or transaction pending')
screen()
check(data.exists() and os.access(data,os.W_OK),'missing power control')
check(set(pci.glob('0000:01:*'))=={gpu,audio},'unexpected device')
verify(gpu,6)
verify(audio,0)
if sys.argv[1:]==['check']:sys.exit()
check(sys.argv[1:]==['run'],'mode')
P('/run/mbp-intel-only.attempt').touch(exist_ok=False)
for p in [gpu,audio]:
 write(p/'driver_override',b'mbp_hold\n')
 check(read(p/'driver_override')=='mbp_hold','override')
verify(gpu,6)
log('clear bus master')
sp.run(['/usr/bin/setpci','-s',gpu.name,'COMMAND=0000:0004'],check=True)
for _ in range(3):
 time.sleep(.1)
 verify(gpu,2)
 verify(audio,0)
screen()
log('disable memory decoding')
sp.run(['/usr/bin/setpci','-s',gpu.name,'COMMAND=0000:0002'],check=True)
verify(gpu,0)
for p in [audio,gpu]:
 verify(p,0)
 write(p/'remove',b'1\n')
 check(not p.exists(),'removal')
time.sleep(.8)
screen()
for i in range(3):
 check(not any(pci.glob('0000:01:*')),'PCI endpoints')
 panel()
 time.sleep(.3)

panel()
check(not any(pci.glob('0000:01:*')),'PCI endpoints remain')
try:
 write(port,b'80\n')
 check(read(port)=='80' and not any(pci.glob('0000:01:*')),'unsafe power cut')
 write(data,bytes([1]))
 write(data,bytes([0]))
finally:write(port,b'0\n')
time.sleep(.7)
status=gmux()
log(status)
check('display=IGD' in status and 'dgpu_power=off' in status and not any(pci.glob('0000:01:*')),'final state')
log('finished')
