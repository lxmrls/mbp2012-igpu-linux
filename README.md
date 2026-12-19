# MacBook Pro 2012 Retina — Intel iGPU on Linux

Run the mid-2012 15" Retina MacBook Pro (**MacBookPro10,1**, Ivy Bridge, Intel HD 4000 +
NVIDIA GK107 GT 650M) as an efficient Linux daily driver: drive the internal 2880×1800
Retina panel from the **Intel iGPU** and power the **discrete NVIDIA GPU off**, saving
roughly **10–15 W** and running noticeably cooler.

The core of this is a **hand-built Intel VBT** (Video BIOS Table) that makes the `i915`
driver light the internal eDP panel — something Apple's firmware normally prevents on Linux.
As far as I can tell this is the first working VBT published for this model.

> Tested on a mid-2012 15-inch Retina MacBook Pro with Ubuntu 24.04.5 LTS,
> GNOME Wayland and kernel 6.8.0-155-generic. The older Ubuntu 22.04 instructions
> remain in Git history. Validate again on different kernels.

## The problem

On this machine the internal panel is wired through a mux (`apple_gmux`) between the two GPUs.
Under Linux the panel lands on the NVIDIA GPU (nouveau), which cannot reclock the Kepler chip,
so it sits pinned at high power doing nothing.

You would think you could just switch the panel to the Intel iGPU. But `i915` refuses:

```
i915 0000:00:02.0: [drm] Failed to find VBIOS tables (VBT)
i915 0000:00:02.0: [drm] [ENCODER:78:DP A] failed to retrieve link info, disabling eDP
```

Apple's firmware **allocates** the Intel graphics OpRegion but never fills in the VBT — macOS
uses hardcoded `ig-platform-id` tables instead, so the firmware has no reason to generate one.
Without the VBT, `i915` doesn't know the eDP panel exists and disables it. No firmware trick
(`apple_set_os`, `gpu-power-prefs`) makes the firmware produce a VBT, because it never had one.

## The fix

Build a minimal VBT from scratch that declares the internal eDP panel on DDI port A, and hand
it to `i915` via the `i915.vbt_firmware=` kernel parameter. `vbt/mkvbt.py` generates it
(298 bytes, blocks 1/2/40/27, `child_dev_size=33` for BDB 170). `i915` accepts it and trains
the eDP link:

```
Found valid VBT firmware "i915/vbt.bin"
VBT signature "$VBT MACBOOKPRO10,1", BDB version 170
Port A VBT info: ... DP:1 eDP:1
[CONNECTOR:79:eDP-2][ENCODER:78:DP A] Link Training passed at link rate = 270000, lane count = 4
```

The second half of the problem is the display **mux**. Apple's firmware routes the panel to
the NVIDIA GPU unless the `gpu-power-prefs` NVRAM variable says otherwise, that variable can
only be written from macOS, and macOS rewrites it on every boot — so a setup that depends on
it breaks the first time you boot macOS. This repo instead flips the mux **from Linux**: a
`modprobe` install hook (`gmux/`) switches the gmux to Intel immediately before `i915` loads,
so `i915` finds the panel at probe time. The dedicated Intel profile keeps Nouveau
and the firmware framebuffer out of the boot and retires the GPU separately.

## Rebuild on Ubuntu 24.04

Use a conventional SATA disk with an ext4 root, /boot on root, and GRUB. Check the root layout and installed kernel first. Early KMS, separate /boot, encrypted boot prompts and other Macs have not been validated. Save a recovery USB and back up GRUB and any local overrides. Skipping the firmware framebuffer can leave the display blank until i915 loads. Keep the menu accessible.

```sh
git clone https://github.com/lxmrls/mbp2012-igpu-linux
cd mbp2012-igpu-linux
sudo apt install build-essential pciutils psmisc util-linux mesa-utils python3
./tests/rebuild.sh
sudo scripts/install.sh base
sudo grub-reboot mbp-intel-only
```

Restart manually. The base installer leaves the default selection alone. It builds gmuxctl, installs the VBT and modprobe rules, the service and timer, and a GRUB generator that resolves the root UUID and newest generic kernel with a matching initramfs. It preserves 40_custom. Check any existing external entry for stale kernel paths. Older versions wrote a fixed kernel there.

After one minute confirm the internal panel, rendering, and physical power state.

```sh
cat /proc/cmdline
glxinfo -B
systemctl status mbp-intel-only.service
sudo journalctl -b -u mbp-intel-only.service
sudo /usr/local/bin/dgpu-ctl status
sudo journalctl -kb -p warning
```

Expect Intel HD 4000 acceleration and `active=IGD dgpu=off pci=retired`. The switcheroo file may be absent. Only after confirming this, run `sudo scripts/install.sh default` to select the stable entry ID across updates. Check suspend, resume, battery operation and warm restart on the rebuilt system.

| GRUB selection | Intended use |
|---|---|
| Ubuntu (Intel only - NVIDIA off) | Daily internal display. Nouveau stays blocked. |
| Ubuntu | Existing fallback with the older switcheroo path. |
| Ubuntu (External Display — dGPU on) | Keep NVIDIA powered to drive external ports. |
| [Experimental NVIDIA offload](experimental/) | Optional separate install for the tested kernel. |

## Why the separate Intel profile matters

- Blocking Nouveau alone left simpledrm and GNOME accessing the NVIDIA firmware framebuffer. The Intel entry also skips sysfb_init. The sole framebuffer should belong to i915.
- On one plain Ubuntu boot, powering down before removal produced 55 Nouveau timeouts. The new timer schedules one guarded attempt around 40 seconds after startup. It checks the panel, device identities, unbound drivers, buffers and PCI status. It clears bus mastering, checks pending transactions, disables decoding and removes audio and graphics before GMUX power-off. One observed boot finished at 43.9 seconds without those timeouts. An i915 vbt_get_panel_type warning remained.
- Direct live removal after PRIME caused a delayed kernel fault. See the [experiment notes](experimental/) before considering offload. The daily entry does not support switching.
- HDMI and DisplayPort depend on NVIDIA. Confirm resolution and audio with your own monitor. The generated external option can use an explicitly installed /etc/mbp-lg-c9 marker and edid/lgtv-noscdc.bin for HDMI-A-1. Existing custom external entries take priority.

## Sleep and wake on Ubuntu 24.04

The base installation includes both fixes. On a fresh build, install base as above, reboot into Intel-only and verify GPU retirement before testing sleep. Keep plain Ubuntu available for recovery. An existing base manifest blocks reinstallation. For an older installer-managed system, review local changes and follow the rollback instructions below using the old checkout before installing the new base. Preserve your backups.

- The display went black after a previous wake even though Linux resumed. The GMUX driver had saved NVIDIA routes before the Intel flip. On MacBookPro10,1 with GMUX 3.2.19, the modprobe helper sets the panel and DDC routes to Intel before apple_gmux records them. This applies to Intel-only and live lab boots. Check the early boot log for the verified route. If the driver loads in the initramfs before these helpers are available, the fix may be bypassed.
- Only on Intel-only boots, the systemd sleep hook records whether NVIDIA was already off and absent from PCI. Closing the lid can disable the panel before suspend. After wake a separate service waits up to 20 seconds for the Intel panel, rechecks the routes, PCI devices and graphics buffers, and restores off if needed. If checks fail, inspect the logs and leave power control alone. Never force removal of an active GPU.

Save work, close the lid for at least 30 seconds, reopen it and wait for the panel and service. Verify the same boot, deep sleep entry and exit, Intel rendering and automatic power restoration.

```sh
sudo journalctl -kb -g 'mbp-gmux-preprobe|PM: suspend|DPCD|source OUI'
sudo journalctl -b -u systemd-suspend.service -u mbp-resume-restore.service
sudo /usr/local/sbin/gmuxctl status
sudo /usr/local/bin/dgpu-ctl status
glxinfo -B
```

Expect display and DDC on IGD, Intel HD 4000 rendering and `active=IGD dgpu=off pci=retired`. The restore service is transient. A successful run can disappear from systemctl after completion.

On 2026-12-18, kernel 6.8.0-155-generic resumed the internal panel three times on Intel-only. Only the final 51-second sleep tested the complete revised hook. GMUX reported NVIDIA off within two seconds of wake. This checks the power register, not wattage. Overnight sleep, NVIDIA offload and external-display resume remain unverified.

## Optional tray

Install gir1.2-ayatanaappindicator3-0.1 and python3-gi. Copy tray/dgpu-tray.py to ~/.local/bin with execute permission and tray/dgpu-tray.desktop to ~/.config/autostart. Ensure ~/.local/bin is on the login PATH. If status is unavailable, review sudo permissions for the exact command `/usr/local/bin/dgpu-ctl status`. The installer no longer grants passwordless access to GPU power commands. Hardware-specific charge and Thunderbolt helpers are separate.

## Rollback and validation

Select plain Ubuntu if the new entry fails. Review previous boot logs before retrying. Roll back installed profiles individually in reverse order, starting with default or lab and ending with base.

```sh
sudo scripts/uninstall.sh default
sudo scripts/uninstall.sh base
```

Only run rollback for profiles actually installed. Backups and manifests are in /var/lib/mbp-graphics. A changed file stops rollback for manual review. Reboot after restoring. No installer powers the card on or off. The non-root test uses a temporary filesystem, simulated PCI and GMUX responses, menu syntax validation and restore checks. It cannot validate a new machine's firmware.

## Credits

Reverse-engineered and built interactively with [Claude Code](https://claude.com/claude-code).
VBT structure from the Linux kernel `intel_vbt_defs.h`; validated with `intel_vbt_decode`
(intel-gpu-tools). Shared in the hope it helps other 2012 Retina owners.

## License

MIT — see [LICENSE](LICENSE). The experimental kernel module carries its own GPL-2.0 SPDX notice.
