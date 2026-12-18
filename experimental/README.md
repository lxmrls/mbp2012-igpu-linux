# Experimental GT 650M offload

Only for MacBookPro10,1 on Ubuntu kernel 6.8.0-155-generic. The daily Intel entry blocks Nouveau for the whole boot. The lab entry instead defers binding until requested. Intel continues driving the display. Keep the computer on AC power, save work, avoid suspend, and keep a recovery boot available. These experiments can freeze the machine or cause a delayed kernel fault. Do not downgrade or disable kernel security to use this option.

After verifying the base profile, check the running kernel, review the source, and build locally. The installer checks module lockdown, compiles the GPL module against the running kernel headers and pins the resulting SHA-256 in the installed helper. No prebuilt module is distributed.

```sh
uname -r
sudo apt install linux-headers-$(uname -r) curl libgbm1 libegl1 libgles2 mesa-utils
sudo scripts/install.sh lab
experimental/install-user.sh
sudo grub-reboot mbp-live-lab
```

Restart manually. At first the card has power with no driver attached. Use the on command before the first off. Run applications as the desktop user. Close the test window before requesting shutdown.

```sh
sudo mbp-live status
sudo mbp-live on
python3 experimental/offscreen.py nvidia
~/.local/bin/mbp-vgl glxgears
sudo mbp-live off
```

The installer extracts the pinned [VirtualGL 3.1.5 release](https://github.com/VirtualGL/virtualgl/releases/tag/3.1.5) under the user's home directory. The wrapper selects the NVIDIA EGL device and copies rendered frames to X11. The temporary Mutter ignore rule expires at reboot. HDMI audio stays unbound. Two visible glxgears cycles completed on the test machine, including a refusal when an app still had the GPU open. The frame counter does not measure displayed FPS. ChatGPT showed a black window despite GPU activity. Use native Wayland for it.

## Why direct PRIME removal is dangerous

An earlier switcheroo resume encountered inaccessible PCI space and a DMA fault. After a different test using direct PRIME, empty DRM client and fuser lists still missed retained buffers. About 12 seconds after removal, Intel workqueue cleanup reached nouveau_gem_prime_unpin and hit a TTM null pointer. A warm reboot stalled. Do not use DRI_PRIME, legacy OFF, manual unbind or forced module removal in this mode.

The monitor samples DMA-BUF and the controller checks driver references and clients, unloads Nouveau without force, then waits for delayed errors. Sampling cannot prove buffer lifetimes. A busy refusal permits closing clients and retrying. On a monitor alarm or partial transition, reboot into Intel-only. Inspect the journal for mbp-live-watch.service and /var/log/mbp-live-*.log. Do not retry a failed power transition blindly.

## Rollback

Reboot into Intel-only first, then run `sudo scripts/uninstall.sh lab`. If installed by install-user.sh, move ~/.local/bin/mbp-vgl and ~/.local/share/mbp-live/vgl into a backup directory. The lab entry disappears on GRUB regeneration if its pinned kernel is missing. Porting this to a new kernel requires rechecking driver matching, PCI enumeration, BARs, module API, render node numbering, and GMUX and buffer semantics.
