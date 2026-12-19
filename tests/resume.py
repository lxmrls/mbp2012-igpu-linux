"""Exercise lid-close bookkeeping in a temporary tree without touching hardware."""
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    def put(name, text):
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)

    src = Path('intel/mbp-resume-power').read_text()
    for prefix in ('/sys/', '/proc/', '/run/', '/usr/'):
        src = src.replace(prefix, tmp + prefix)
    put('hook', src)
    put('usr/local/sbin/gmuxctl', '#!/bin/sh\ncat status\n')
    put('usr/bin/systemd-run', '#!/bin/sh\ntouch queued\n')
    for tool in ('usr/local/sbin/gmuxctl', 'usr/bin/systemd-run'):
        (root/tool).chmod(0o755)

    def invoke(*args):
        subprocess.run([sys.executable, '-I', 'hook', *args], cwd=root, check=True)

    put('proc/cmdline', 'mbp_intel_only module_blacklist=nouveau initcall_blacklist=sysfb_init')
    put('sys/class/dmi/id/product_name', 'MacBookPro10,1')
    put('sys/class/graphics/fb0/name', 'i915drmfb')
    put('sys/kernel/debug/apple_gmux/selected_port', '0')
    put('run/mbp-intel-only.attempt', '')
    pci = 'sys/bus/pci/devices/'
    put(pci+'0000:00:01.0/pci_bus/0000:01/uevent', '')
    put(pci+'0000:00:02.0/drm/card0/card0-eDP-1/enabled', 'disabled')
    (root/pci/'0000:00:02.0/driver').symlink_to('i915')
    marker = root/'run/mbp-restore-dgpu-off'
    for power in ('on', 'off'):
        put('status', 'version=3.2.19\ndisplay=IGD ok\nddc=IGD ok\ndgpu_power='+power)
        invoke('pre', 'suspend')
        assert marker.exists() == (power == 'off')
        invoke('post', 'suspend')
        assert (root/'queued').exists() == (power == 'off')
    invoke('deferred')
    assert not marker.exists()
    put('proc/cmdline', 'mbp_live_lab')
    invoke('pre', 'suspend')
    assert not marker.exists()
