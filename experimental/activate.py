import os, sys, time, subprocess, signal
from pathlib import Path as P
def require(ok,msg):
 if not ok: raise RuntimeError(msg)
def read(p): return P(p).read_text().strip()
def gmux():
 return subprocess.check_output(['/usr/local/sbin/gmuxctl','status'],text=True,timeout=2).strip()
def checkbus():
 require(not any(pci.glob('0000:01:00.*')), 'GPU enumerated')
 require(read('/sys/class/drm/card0-eDP-1/enabled')=='enabled','panel changed')
def link():
 b=os.pread(fd,2,0xb2)
 require(len(b)==2 and b!=b'\xff\xff','bridge unavailable')
 return int.from_bytes(b,'little')
def write(p,b):
 with p.open('wb',buffering=0) as f: require(f.write(b)==len(b),'short write')
def power(n):
 require(read(port)=='80','wrong port')
 write(data,bytes([1]))
 write(data,bytes([n]))
def log(s):
 print(f'{time.monotonic():.6f} {s}',flush=True)
 if live:os.fsync(1)
def observe(duration):
 end=time.monotonic()+duration
 prev=None
 while True:
  val=link()
  if val!=prev:
   log(f'link={val:04x} training={bool(val&0x800)} lanes={(val>>4)&63}')
   prev=val
  checkbus()
  if time.monotonic()>=end: break
  time.sleep(.005)
def gpe():return read('/sys/firmware/acpi/interrupts/gpe16')
require(sys.argv[1:] in (['check'],['trial']), 'check or trial')
live=sys.argv[1]=='trial'
guard=P('/sys/module/mbp_guard/parameters/guarded')
scan=P('/sys/class/pci_bus/0000:01/rescan')
auto=P('/sys/bus/pci/drivers_autoprobe')
require(scan.resolve().parent.parent.parent==P('/sys/bus/pci/devices/0000:00:01.0').resolve(),'bus path')
log('autoprobe='+read(auto)+' guard loaded='+str(guard.exists()))
pci=P('/sys/bus/pci/devices')
bridge=pci/'0000:00:01.0'
port=P('/sys/kernel/debug/apple_gmux/selected_port')
data=port.with_name('selected_port_data')
require('mbp_live_lab' in read('/proc/cmdline').split() and os.uname().release=='6.8.0-155-generic','boot changed')
require(read('/sys/class/dmi/id/product_name')=='MacBookPro10,1','model')
require(read(bridge/'device')=='0x0151' and read(bridge/'vendor')=='0x8086','bridge')
require(any(read(x)=='1' for x in P('/sys/class/power_supply').glob('*/online')),'AC')
checkbus()
require(read(port)=='0' and data.exists(),'selector busy')
fd=os.open(bridge/'config',os.O_RDONLY)
require(os.pread(fd,1,0xa0)==b'\x10','PCIe capability')
before=gmux()
require('version=3.2.19' in before and 'display=IGD' in before and 'dgpu_power=off' in before,'initial state')
log(before+' GPE '+gpe())
observe(.06)
def identifier(address):
 return subprocess.check_output(['/usr/bin/setpci','-r','-A','intel-conf1','-s',address,'0.l'],text=True,timeout=1).strip()
require(identifier('0000:00:01.0')=='01518086','bridge read failed')
require(os.pread(fd,2,0x19)==bytes([1,1]),'unexpected bus routing')
bind=P('/sys/bus/pci/drivers/nouveau/bind')
require(bind.exists() and not (bind.parent.parent/'mbp_hold').exists(),'driver state')
if not live:sys.exit(0)
require(not guard.exists() and read(auto)=='1' and not P('/sys/module/mbp_attach').exists(),'module or probe state')
import hashlib
module=P(__file__).resolve().with_name('mbp_attach.ko')
require(hashlib.sha256(module.read_bytes()).hexdigest()=='@MODULE_SHA256@','module changed')
require(os.uname().release=='6.8.0-155-generic','kernel changed')
signal.signal(signal.SIGHUP,signal.SIG_IGN)
signal.signal(signal.SIGTERM,signal.SIG_IGN)
signal.signal(signal.SIGINT,signal.SIG_IGN)
try:
 write(port,b'80\n')
 require(read(port)=='80','selector mismatch')
 checkbus()
 log('begin single power pulse')
 try:
  power(3)
  observe(.45)
  mid=gmux()
  log(mid+' GPE '+gpe())
  require('display=IGD' in mid and 'dgpu_power=on' in mid,'unexpected on state')
  observe(1.6)
  targets=[pci/('0000:01:00.'+str(i)) for i in range(2)]
  for p,expected in zip(targets,['0fd510de','0e1b10de']):
   found=identifier(p.name)
   log(p.name+' '+found)
   require(found==expected,'wrong ID')
  try:
   log('disable automatic probing')
   write(auto,b'0\n')
   require(read(auto)=='0','not armed')
   checkbus()
   log('starting isolated discovery, BAR assignment, BOOT0 read and registration with both drivers held')
   subprocess.run(['/usr/sbin/insmod',str(module),'run_once=1'],check=True)
   log('registered under override')
   subprocess.run(['/usr/sbin/rmmod','mbp_attach'],check=True)
   log('module unloaded')
   gpu,audio=targets
   for p in targets:
    require(read(p/'driver_override')=='mbp_hold' and not (p/'driver').is_symlink(),'unexpected binding')
    log(p.name+' held')
  finally:
   write(auto,b'1\n')
   require(read(auto)=='1','restore failed')
   log('automatic probing restored')
 finally:
  if not any(pci.glob('0000:01:*')):
   power(0)
   log('off requested')
  else: log('PCI present, leaving powered')
finally:
 write(port,b'0\n')
require('display=IGD' in gmux() and read(port)=='0','display or selector')
require(read(gpu/'driver_override')=='mbp_hold' and read(audio/'driver_override')=='mbp_hold','override changed')
log('setting GPU override to nouveau')
write(gpu/'driver_override',b'nouveau\n')
require(read(gpu/'driver_override')=='nouveau','GPU override')
log('begin Nouveau bind')
write(bind,gpu.name.encode())
log('bind returned')
require((gpu/'driver').resolve()==bind.parent and not (audio/'driver').is_symlink(),'binding state')
log(gmux())
log('finished')
