"""Read-only DMA-BUF evidence. Absence of evidence never authorizes hot removal."""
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
import subprocess as sp, time, sys
from pathlib import Path as P
def require(ok,why):
    if not ok: raise RuntimeError(why)
def read(p):return P(p).read_text().strip()
def check():
    require(not P('/run/mbp-live/unsafe').exists(),'monitor flagged buffer sharing')
    require(time.time()-P('/run/mbp-live/ready').stat().st_mtime<2,'monitor not current')
    require(sp.run(['/usr/bin/systemctl','is-active','--quiet','mbp-live-watch.service']).returncode==0,'monitor stopped')
    require('mbp_live_lab' in read('/proc/cmdline').split(),'wrong boot')
    require(read('/sys/class/graphics/fb0/name')=='i915drmfb' and not P('/sys/class/graphics/fb1').exists(),'framebuffer')
    require(read('/sys/class/drm/card0-eDP-1/enabled')=='enabled','panel')
    require('display=IGD' in sp.check_output(['/usr/local/sbin/gmuxctl','status'],text=True,timeout=3),'mux')
    require(read('/sys/module/nouveau/refcnt')=='0','module in use')
    require(read('/sys/module/nouveau/parameters/runpm')=='0','runtime PM')
    require(not (audio/'driver').is_symlink() and read(audio/'driver_override') in ('mbp_hold','none'),'audio bound')
    require((gpu/'driver').resolve().name=='nouveau','GPU driver')
    require((gpu/'drm/card1').exists() and (gpu/'drm/renderD129').exists(),'device mapping')
    require(all(read(p)=='disabled' for p in P('/sys/class/drm').glob('card1-*/enabled')),'display attached')
    require(len(read('/sys/kernel/debug/dri/1/clients').splitlines())==1,'DRM clients')
    used=sp.run(['/usr/bin/fuser','/dev/dri/card1','/dev/dri/renderD129'],capture_output=True)
    require(used.returncode==1 and not used.stdout and not used.stderr,'device busy')
    inspect(P('/sys/kernel/debug/dma_buf/bufinfo').read_text())
    require(not int(read('/proc/sys/kernel/tainted'))&128,'kernel oops')
gpu=P('/sys/bus/pci/devices/0000:01:00.0')
audio=gpu.with_name('0000:01:00.1')
for i in range(5):
    check()
    time.sleep(.4)
print('preflight passed',flush=True)
if sys.argv[1:]==['release']:
    (gpu/'driver_override').write_text('mbp_hold\n')
    check()
    P('/run/mbp-live/releasing').touch()
    sp.run(['/usr/sbin/rmmod','nouveau'],check=True)
    require(not (gpu/'driver').is_symlink() and not P('/sys/module/nouveau').exists(),'still bound')
    print('unloaded',flush=True)
