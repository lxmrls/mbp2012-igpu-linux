#!/bin/bash
# Extract the verified amd64 VirtualGL release without running package install scripts.
set -euo pipefail
[[ $EUID != 0 && $(uname -m) == x86_64 ]]
here=$(cd "$(dirname "$0")" && pwd)
base="$HOME/.local/share/mbp-live"
launcher="$HOME/.local/bin/mbp-vgl"
[[ ! -e $base/vgl && ! -e $launcher ]] || { echo "Existing VirtualGL files. Review before installing."; exit 1; }
mkdir -p "$base" "$HOME/.local/bin"
tmp=$(mktemp -d "$base/.extract.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
curl --fail --location --proto '=https' --proto-redir '=https' \
  https://github.com/VirtualGL/virtualgl/releases/download/3.1.5/virtualgl_3.1.5_amd64.deb -o "$tmp/vgl.deb"
echo "df3f7788ce41b182a47c0d298e5cd6d2d63579522cb41825970b7726e825485e  $tmp/vgl.deb" | sha256sum -c -
dpkg-deb -x "$tmp/vgl.deb" "$tmp/vgl"
test -x "$tmp/vgl/opt/VirtualGL/bin/vglrun"
mv "$tmp/vgl" "$base/vgl"
install -m755 "$here/mbp-vgl" "$launcher"
