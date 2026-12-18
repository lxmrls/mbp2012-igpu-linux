"""Run a copy against a disposable sysfs tree. No real device commands."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
import sys
source=Path('mbp-intel-only.py').read_text()
def trial(root,case):
    def put(path,text=''):
        p=root/path
        p.parent.mkdir(exist_ok=True,parents=True)
        p.write_text(text)
        return p
    pci='sys/bus/pci/devices/'
    ig=pci+'0000:00:02.0'
    put(ig+'/drm/card3/card3-eDP-4/enabled','disabled' if case=='panel' else 'enabled')
    (root/ig/'driver').symlink_to(root/'i915')
    put('sys/class/graphics/fb0/name','i915drmfb')
    (root/'sys/class/graphics/fb0/device').symlink_to(root/ig)
    put('sys/class/dmi/id/product_name','MacBookPro10,1')
    put('proc/cmdline','module_blacklist=nouveau initcall_blacklist=sysfb_init mbp_intel_only '+case)
    put('sys/kernel/debug/dma_buf/bufinfo','Total 0 objects, 0 bytes' if case!='shared' else '00004096 0 0 1 nouveau 01 name\nAttached Devices:\nTotal 1 devices attached\nTotal 1 objects, 4096 bytes')
    if case=='firmware':put('sys/bus/platform/devices/simple-framebuffer.0')
    if case=='loaded':put('sys/module/nouveau')
    for n in '01':
        p=put(pci+'0000:01:00.'+n+'/enable','0').parent
        if case=='bound'+n:(p/'driver').symlink_to(root/'driver')
    port=put('sys/kernel/debug/apple_gmux/selected_port','0')
    data=put(str(port.relative_to(root))+'_data')
    (root/'run').mkdir()
    state=[6]
    operations=[]
    def output(args,**kwargs):
        if args[0].endswith('gmuxctl'):
            return 'display=IGD version=3.2.19 dgpu_power='+('off' if data.read_bytes()==bytes([0]) else 'on')
        if args[2].endswith('.1'):return '0e1b10de 0000 0000'
        return '0fd510de %04x %04x'%(state[0],32 if case=='pending' else 9)
    def run(args,**kwargs):
        operations.append(args[-1])
        state[0]&=~int(args[-1].split(':')[1],16)
    def remove(p):
        operations.append(p.parent.name)
        if case!='stuck':p.parent.rename(root/p.parent.name)
    src=source.replace('subprocess as sp','subprocess as unused').replace('os,sys,time','os,sys as unusedsys,time as unusedtime')
    src=src.replace("'/sys/",repr(str(root))[0]+str(root)+'/sys/').replace("'/proc/", "'"+str(root)+'/proc/').replace("'/run/", "'"+str(root)+'/run/')
    src=src.replace(" log(f'writing", " if p.name=='remove':return remove(p)\n log(f'writing")
    env=dict(remove=remove,sp=SimpleNamespace(run=run,check_output=output),time=SimpleNamespace(monotonic=lambda:0,sleep=lambda t:None),sys=SimpleNamespace(argv=['test','run'],stdout=sys.stdout))
    try:exec(src,env)
    except (RuntimeError,ValueError):
        assert case!='ok' and not data.read_bytes(),case
        if case!='stuck':assert not operations,case
    else:
        assert case=='ok' and data.read_bytes()==bytes([0]) and port.read_text().strip()=='0'
        assert operations==['COMMAND=0000:0004','COMMAND=0000:0002','0000:01:00.1','0000:01:00.0']
for case in ['ok','bound0','bound1','dgpu_keep_on','firmware','loaded','panel','shared','pending','stuck']:
    with TemporaryDirectory() as tmp,redirect_stdout(StringIO()):trial(Path(tmp),case)
    print('passed',case)
