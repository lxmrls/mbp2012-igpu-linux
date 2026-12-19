#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $EUID != 0 ]]
for f in gmux/gmux-igd-hook tray/dgpu-ctl intel/entries experimental/43_mbp_live scripts/*.sh; do sh -n "$f"; done
for f in experimental/{mbp-live,mbp-vgl,install-user.sh}; do bash -n "$f"; done
python3 -m compileall -q intel experimental scripts
sh -n gmux/mbp-gmux-preprobe
python3 tests/preprobe.py
python3 tests/resume.py
python3 -m py_compile intel/mbp-resume-power
./tests/rebuild.sh
