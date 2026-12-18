"""Record changes in cross-device sharing and NVIDIA DRM clients. Never writes sysfs."""
from pathlib import Path as P
import re, sys, time, glob
def snapshot():
    raw=P('/sys/kernel/debug/dma_buf/bufinfo').read_text()
    rows=re.findall(r'^(\d+)\s+[0-9a-f]+\s+[0-9a-f]+\s+[0-9a-f]+\s+(\S+)\s+(\d+)\s+[^\n]*\n(.*?)^Total (\d+) devices attached$',raw,re.M|re.S)
    totals=re.findall(r'^Total (\d+) objects, (\d+) bytes$',raw,re.M)
    if totals!=[(str(len(rows)),str(sum(int(row[0]) for row in rows)))]:
        raise RuntimeError('incomplete buffer list')
    shared=[]
    for size,driver,ino,detail,n in rows:
        if driver!='i915' or int(n) or '01:00.' in detail or 'nouveau' in detail:
            shared.append((ino,driver,size,n,detail.split('Attached Devices:')[-1].strip()))
    pci=P('/sys/bus/pci/devices/0000:01:00.0')
    cards=[d for d in pci.glob('drm/card*') if d.name[4:].isdigit()]
    clients=[]
    for card in cards:
        clients.extend((P('/sys/kernel/debug/dri')/card.name[4:]/'clients').read_text().splitlines()[1:])
    return pci.exists(),[c.name for c in cards],clients,shared

# An interrupted monitor or any observed sharing requires a reboot before removal.
state=P('/run/mbp-live')
try:
    while True:
        present,cards,clients,shared=snapshot()
        if not cards and (state/'releasing').exists() and not shared:break
        if not present or cards!=['card1'] or shared:
            raise RuntimeError(f'No live removal: {cards=} {shared=}')
        (state/'ready').touch()
        time.sleep(.2)
except Exception:
    (state/'unsafe').touch()
    raise
