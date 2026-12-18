"""Isolated lab mode only, pinned to the tested Mac and kernel."""
import fcntl, os, sys, time, subprocess as sp
from pathlib import Path as P
def check(ok,msg):
    if not ok: raise RuntimeError(msg)
def read(p): return P(p).read_text().strip()
def run(*args): sp.run(args,check=True)
def output(*args): return sp.check_output(args,text=True,timeout=5)
def clean():
    check(not (state/'unsafe').exists(),'Buffer monitor flagged. Reboot to Intel-only.')
    check(not int(read('/proc/sys/kernel/tainted'))&128,'Kernel fault. Reboot.')
def helper(name,arg):
    run('/usr/bin/python3','-I','-u',base/name,arg)
def hardware():
    clean()
    check(any(read(p)=='1' for p in P('/sys/class/power_supply').glob('*/online')),'Connect AC power.')
    check(read('/sys/class/drm/card0-eDP-1/enabled')=='enabled','Intel panel')
    check(read('/sys/class/graphics/fb0/name')=='i915drmfb' and not P('/sys/class/graphics/fb1').exists(),'framebuffer')
    status=output('/usr/local/sbin/gmuxctl','status')
    print(status)
    check('version=3.2.19' in status and 'display=IGD' in status,'mux')
    return status
def activate():
    check(not (state/'active').exists() and not P('/sys/module/nouveau').exists(),'Already active or unmanaged driver')
    status=hardware()
    cold=gpu.exists()
    if cold:
        check('dgpu_power=on' in status and read(gpu/'driver_override')=='mbp_hold','unexpected PCI state')
        check(read(audio/'driver_override')=='none' and not (audio/'driver').is_symlink(),'HDMI')
        check(not (gpu/'driver').is_symlink() and read(gpu/'device')=='0x0fd5' and read(gpu/'vendor')=='0x10de','GPU')
    else:
        check('dgpu_power=off' in status and not audio.exists(),'partial state')
    run('/usr/bin/install','-D','-m','644',base/'72-mbp-offload.rules','/run/udev/rules.d/72-mbp-offload.rules')
    run('/usr/bin/udevadm','control','--reload')
    run('/usr/sbin/modprobe','--ignore-install','nouveau','runpm=0')
    check(read('/sys/module/nouveau/parameters/runpm')=='0','runtime PM')
    if cold:
        (gpu/'driver_override').write_text('nouveau\n')
        P('/sys/bus/pci/drivers/nouveau/bind').write_text(gpu.name)
    else:
        helper('activate.py','trial')
    run('/usr/bin/udevadm','settle','--timeout=8')
    check((gpu/'driver').resolve().name=='nouveau' and (gpu/'drm/card1').exists(),'driver')
    check('mutter-device-ignore' in output('/usr/bin/udevadm','info','-q','property','/sys/class/drm/card1'),'Mutter tag')
    check('dgpu_power=on' in hardware(),'power')
    (state/'ready').unlink(missing_ok=True)
    run('/usr/bin/systemctl','start','mbp-live-watch.service')
    time.sleep(1)
    helper('release.py','check')
    (state/'active').touch()
    print('NVIDIA ready for mbp-vgl. Avoid DRI_PRIME.')
def retire():
    check((state/'active').exists(),'No managed driver. If freshly booted use on first.')
    check('dgpu_power=on' in hardware(),'power')
    helper('release.py','release')
    run('/usr/bin/systemctl','stop','mbp-live-watch.service')
    clean()
    print('Driver unloaded. Checking for delayed faults.')
    time.sleep(16)
    clean()
    helper('retire.py','run')
    check('dgpu_power=off' in hardware(),'final power')
    for name in ('active','releasing','ready'):
        (state/name).unlink(missing_ok=True)
    print('NVIDIA off, Intel panel active.')
base=P(__file__).resolve().parent
state=P('/run/mbp-live')
gpu=P('/sys/bus/pci/devices/0000:01:00.0')
audio=gpu.with_name('0000:01:00.1')
cmd=set(read('/proc/cmdline').split())
check({'mbp_live_lab','initcall_blacklist=sysfb_init','modprobe.blacklist=nouveau'}<=cmd and not {'dgpu_keep_on','mbp_intel_only'}&cmd,'wrong boot')
check(os.uname().release=='6.8.0-155-generic' and read('/sys/class/dmi/id/product_name')=='MacBookPro10,1','unsupported platform')
state.mkdir(mode=0o755,exist_ok=True)
lock=(state/'lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
check(not (state/'releasing').exists(),'Interrupted removal. Reboot to Intel-only.')
{'on':activate,'off':retire}[sys.argv[1]]()
