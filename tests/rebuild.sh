#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]]
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
mkdir -p "$root/etc/grub.d" "$root/boot"
echo 'existing dgpu_keep_on' > "$root/etc/grub.d/40_custom"
echo 'original' > "$root/etc/grub.d/42_mbp_intel"
export MBP_TEST_BOOT="$root/boot" MBP_TEST_CUSTOM="$root/etc/grub.d/40_custom" MBP_TEST_UUID=abcd-1234
for i in vmlinuz-6.8.0-{155,166}-generic initrd.img-6.8.0-155-generic; do echo test > "$root/boot/$i"; done
./scripts/install.sh base --stage "$root"
hook="$root/usr/lib/systemd/system-sleep/mbp-resume-power"
test "$(readlink "$hook")" = /usr/local/sbin/mbp-resume-power
test -x "$root/usr/local/sbin/mbp-resume-power"
test -x "$root/usr/local/sbin/mbp-gmux-preprobe"
cmp gmux/mbp-gmux-preprobe.conf "$root/etc/modprobe.d/mbp-gmux-preprobe.conf"
entries="$root/etc/grub.d/42_mbp_intel"
"$entries" > "$root/boot/test.cfg"
grub-script-check "$root/boot/test.cfg"
grep -q 'vmlinuz-6.8.0-155-generic root=UUID=abcd-1234' "$root/boot/test.cfg"
! grep -q dgpu_keep_on "$root/boot/test.cfg" || exit 1
MBP_TEST_CUSTOM=/dev/null "$entries" > "$root/boot/test.cfg"
grep -q dgpu_keep_on "$root/boot/test.cfg"
grub-script-check "$root/boot/test.cfg"
./scripts/install.sh default --stage "$root"
if ./scripts/uninstall.sh base --stage "$root"; then exit 1; fi
if [[ $(uname -r) == 6.8.0-155-generic && -f /lib/modules/$(uname -r)/build/Makefile ]]; then
    ./scripts/install.sh lab --stage "$root"
    lib="$root/usr/local/lib/mbp-live"
    grep -q "$(sha256sum "$lib/mbp_attach.ko" | cut -d' ' -f1)" "$lib/activate.py"
    "$entries" lab | grub-script-check
    ./scripts/uninstall.sh lab --stage "$root"
fi
./scripts/uninstall.sh default --stage "$root"
cp "$entries" "$root/saved"
echo changed >> "$entries"
if ./scripts/uninstall.sh base --stage "$root"; then exit 1; fi
cp "$root/saved" "$entries"
./scripts/uninstall.sh base --stage "$root"
grep -qx 'existing dgpu_keep_on' "$root/etc/grub.d/40_custom"
grep -qx original "$entries"
test ! -e "$root/usr/local/sbin/gmuxctl"
test ! -L "$root/etc/systemd/system/timers.target.wants/mbp-intel-only.timer"
(cd intel && python3 -B test_boot.py)
systemd-analyze verify ./intel/mbp-intel-only.{service,timer} ./experimental/mbp-live-watch.service

test ! -L "$hook"
test ! -e "$root/usr/local/sbin/mbp-resume-power"
test ! -e "$root/usr/local/sbin/mbp-gmux-preprobe"
test ! -e "$root/etc/modprobe.d/mbp-gmux-preprobe.conf"
echo 'Staged rebuild checks passed'
