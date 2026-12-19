from pathlib import Path
import subprocess,tempfile
s=Path('gmux/mbp-gmux-preprobe').read_text()
for args,expected in [('mbp_intel_only',True),('mbp_live_lab',True),('mbp_intel_only gmux_noflip',False),('dgpu_keep_on',False),('nomodeset mbp_live_lab',False),('',False)]:
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)
  fake=p/'ctl'
  fake.write_text("""#!/bin/sh
if [ "$1" = igd ]; then touch flipped; exit 0; fi
echo version=3.2.19
if test -e flipped; then echo 'display=IGD ok'; echo 'ddc=IGD ok'; else echo 'display=DIS ok'; fi
""")
  fake.chmod(0o755)
  script=s.replace('$(cat /proc/cmdline)',args).replace('$(cat /sys/class/dmi/id/product_name)','MacBookPro10,1').replace('/sys/module/apple_gmux','absent').replace('/run/mbp-gmux-probe.lock','lock').replace('/dev/kmsg','log').replace('/usr/local/sbin/gmuxctl',str(fake)).replace('exec modprobe','exec echo')
  result=subprocess.check_output(['sh','-c',script,'test','opt=1'],cwd=d,text=True)
  assert result.strip()=='--ignore-install apple_gmux opt=1'
  assert (p/'flipped').exists()==expected
  if expected: assert 'verified Intel' in (p/'log').read_text()
print('6 simulated boot paths passed')
