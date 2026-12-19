"""Install a single graphics profile, retaining a reversible file manifest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[1]
KERNEL = '6.8.0-155-generic'
BASE = {
    'gmux/mbp-gmux-preprobe': 'usr/local/sbin/mbp-gmux-preprobe',
    'gmux/mbp-gmux-preprobe.conf': 'etc/modprobe.d/mbp-gmux-preprobe.conf',
    'intel/mbp-resume-power': 'usr/local/sbin/mbp-resume-power',
    'vbt/vbt.bin': 'lib/firmware/i915/vbt.bin',
    'gmux/gmux-igd-hook': 'usr/local/sbin/gmux-igd-hook',
    'gmux/gmux-igd.conf': 'etc/modprobe.d/gmux-igd.conf',
    'tray/dgpu-ctl': 'usr/local/bin/dgpu-ctl',
    'intel/entries': 'etc/grub.d/42_mbp_intel',
    'intel/80-mbp-panel.cfg': 'etc/default/grub.d/80-mbp-panel.cfg',
    'intel/mbp-intel-only.py': 'usr/local/sbin/mbp-intel-only.py',
}
for name in ('mbp-intel-only.timer', 'mbp-intel-only.service', 'dgpu-off.service'):
    BASE['intel/'+name] = 'etc/systemd/system/'+name
LAB = {
    'experimental/43_mbp_live': 'etc/grub.d/43_mbp_live',
    'experimental/mbp-live': 'usr/local/bin/mbp-live',
    'experimental/mbp-live-watch.service': 'etc/systemd/system/mbp-live-watch.service',
}
for name in ('control.py', 'activate.py', 'monitor.py', 'release.py', 'retire.py', '72-mbp-offload.rules'):
    LAB['experimental/'+name] = 'usr/local/lib/mbp-live/'+name
PROFILES = {'base': BASE, 'lab': LAB,
            'default': {'intel/90-mbp-intel.cfg': 'etc/default/grub.d/90-mbp-intel.cfg'}}


def require(condition, reason):
    if not condition:
        raise SystemExit(reason)


def run(*args):
    subprocess.run(args, check=True)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def digest(path):
    if path.is_symlink():
        return 'link:' + os.readlink(path)
    if path.exists():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    return None


def refresh():
    run('systemctl', 'daemon-reload')
    run('update-grub')
    run('grub-script-check', '/boot/grub/grub.cfg')


def restore(root, store, manifest):
    for name, record in reversed(list(manifest.items())):
        target = root/name
        if record['original'] is None:
            target.unlink(missing_ok=True)
        else:
            original = store/name
            require(digest(original) == record['original'], f'Invalid backup for {name}')
            run('cp', '-a', '--remove-destination', original, target)


def install(root, store, profile, live, tmp):
    require(not store.exists(), f'{store} already exists. Review it before reinstalling.')
    sources = {name: REPO/src for src, name in PROFILES[profile].items()}
    links = {}
    if profile != 'base':
        require((root/'etc/grub.d/42_mbp_intel').is_file(), 'Install base first.')
    if profile == 'base':
        hook = 'usr/lib/systemd/system-sleep/mbp-resume-power'
        target = '/usr/local/sbin/mbp-resume-power'
        if (root/hook).is_symlink():
            require(os.readlink(root/hook) == target, 'Unexpected sleep hook link')
        else:
            require(not (root/hook).exists(), 'Existing sleep hook')
            links[hook] = target
        tool = tmp/'gmuxctl'
        run('gcc', '-static', '-O2', '-Wall', '-o', tool, REPO/'gmux/gmuxctl.c')
        sources['usr/local/sbin/gmuxctl'] = tool
        for target, unit in [('timers','mbp-intel-only.timer'), ('graphical','dgpu-off.service')]:
            name = f'etc/systemd/system/{target}.target.wants/{unit}'
            dest = root/name
            if dest.is_symlink():
                require(dest.resolve()==(root/'etc/systemd/system'/unit).resolve(), 'Unexpected unit link')
                continue
            links[name] = '../'+unit
    if profile == 'lab':
        require(os.uname().release == KERNEL, 'Lab requires the exact tested kernel')
        if live:
            require('[none]' in Path('/sys/kernel/security/lockdown').read_text(), 'Module lockdown active')
        for name in ('Makefile','mbp_attach.c'):
            shutil.copyfile(REPO/'experimental'/name, tmp/name)
        run('make','-C',f'/lib/modules/{KERNEL}/build',f'M={tmp}','modules')
        module = tmp/'mbp_attach.ko'
        sources['usr/local/lib/mbp-live/mbp_attach.ko'] = module
        name = 'usr/local/lib/mbp-live/activate.py'
        text = sources[name].read_text()
        require(text.count('@MODULE_SHA256@')==1, 'Missing module hash placeholder')
        sources[name] = tmp/'activate.py'
        sources[name].write_text(text.replace('@MODULE_SHA256@',digest(module)))
    if profile == 'default' and live:
        require('mbp_intel_only' in Path('/proc/cmdline').read_text().split(), 'Boot Intel-only once first')
        require(output('systemctl','is-active','mbp-intel-only.service')=='active','Power-off service inactive')
        require('active=IGD dgpu=off pci=retired' in output('/usr/local/bin/dgpu-ctl','status'),'Check GPU status')
    manifest = {}
    for name in [*sources, *links]:
        target = root/name
        require(not target.is_symlink() and (not target.exists() or target.is_file()), f'Unexpected {target}')
        manifest[name] = dict(original=digest(target), installed=digest(sources[name]) if name in sources else 'link:'+links[name])
    store.mkdir(mode=0o700,parents=True)
    for name, rec in manifest.items():
        if rec['original'] is not None:
            (store/name).parent.mkdir(parents=True,exist_ok=True)
            run('cp','-a',root/name,store/name)
    (store/'manifest.json').write_text(json.dumps(manifest,indent=2))
    try:
        for name, src in sources.items():
            executable = name.startswith(('etc/grub.d/', 'usr/local/bin/', 'usr/local/sbin/'))
            run('install','-D','-m','755' if executable else '644',src,root/name)
        for name, link in links.items():
            dest = root/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.symlink_to(link)
        if live:
            refresh()
            cfg = Path('/boot/grub/grub.cfg').read_text()
            require('--id mbp-intel-only' in cfg, 'Intel entry missing')
            if profile == 'default':
                require('set default="mbp-intel-only"' in cfg, 'Default was overridden')
            if profile == 'lab':
                require('--id mbp-live-lab' in cfg, 'Lab entry missing')
    except BaseException:
        restore(root,store,manifest)
        if live:
            refresh()
        store.rename(store.with_name(profile+'-failed-'+str(os.getpid())))
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','rollback'])
    parser.add_argument('profile',choices=PROFILES,nargs='?',default='base')
    parser.add_argument('--stage',type=Path,help='Non-root test directory. Never runs systemctl or GRUB.')
    args = parser.parse_args()
    live = args.stage is None
    if live:
        require(os.geteuid()==0, 'Run as root or use --stage')
        require(Path('/sys/class/dmi/id/product_name').read_text().strip()=='MacBookPro10,1','Unsupported hardware')
        require(output('findmnt','-no','FSTYPE','/')=='ext4' and not os.path.ismount('/boot')
                and output('findmnt','-no','SOURCE','/').startswith('/dev/sd'),
                'Requires direct ext4 root on SATA with /boot on root')
        root = Path('/')
    else:
        root = args.stage.resolve()
        require(os.geteuid()!=0 and root!=Path('/') and root.is_dir(), 'Use a non-root staging directory')
    state = root/'var/lib/mbp-graphics'
    store = state/args.profile
    if args.action=='install':
        with tempfile.TemporaryDirectory() as tmp:
            install(root,store,args.profile,live,Path(tmp))
    else:
        if args.profile=='base':
            require(not any((state/p).exists() for p in ('default','lab')), 'Roll back default and lab first')
        manifest=json.loads((store/'manifest.json').read_text())
        for name,rec in manifest.items():
            require(digest(root/name)==rec['installed'],f'{name} changed since install. Review before restoring.')
        restore(root,store,manifest)
        if live:
            refresh()
        store.rename(store.with_name(args.profile+'-restored-'+str(os.getpid())))
    print(args.action,args.profile,'complete. No module load, reboot or power change requested.')


if __name__=='__main__':
    main()
