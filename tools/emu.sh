#!/bin/bash
# Runs a firmware image in the emulator. usage: emu.sh [image.bin] ; web page on http://127.0.0.1:${PORT:-8027}
# The switch gets its address from passt's DHCP. Settings persist in build/emu/flash.bin until --fresh or a new image is given.
set -eu; cd "$(dirname "$0")/.."; umask 077; D=${EMU_DIR:-build/emu}; mkdir -p "$D"; PORT=${PORT:-8027}
FRESH=0; IMG=; for a in "$@"; do case $a in --fresh) FRESH=1 ;; *) IMG=$a ;; esac; done
if [ -n "$IMG" ] || [ $FRESH = 1 ] || [ ! -f "$D/flash.bin" ]; then python3 -I tools/mkflash.py "${IMG:-stock/stock.bin}" "$D/flash.bin"; fi
# ERASE_CONFIG=1: start with blank settings, as after a power cut during a save
[ -z "${ERASE_CONFIG:-}" ] || python3 -I -c "import sys; f=open(sys.argv[1],'r+b'); f.seek(0x1FE000); f.write(b'\xff'*0x1000)" "$D/flash.bin"
[ -x ${EMU_BIN:-emu/target/release/emu} ] || (cd emu && cargo build --release)
N=$(mktemp -d /tmp/emu-net.XXXXXX)   # SELinux keeps passt out of the project folder
passt -q -f -1 -s "$N/sock" -a 10.99.0.27 -n 24 -g 10.99.0.1 --no-map-gw --no-dhcpv6 --no-ndp --no-ra --no-dhcp-dns --no-dhcp-search -t "127.0.0.1/$PORT:80" -u none & P=$!
trap 'kill $P 2>/dev/null; rm -rf "$N"' EXIT
for _ in $(seq 50); do [ -S "$N/sock" ] && break; sleep 0.1; done; [ -S "$N/sock" ] || { echo "passt did not start"; exit 1; }
# bfc4ab4c: device signature check. It binds the flash chip's unique ID, which the emulated chip does not have.
${EMU_BIN:-emu/target/release/emu} --flash "$D/flash.bin" --save-flash "$D/flash.bin" --net "$N/sock" --minsn "${MINSN:-100000000}" --stub bfc4ab4c=1 ${EMU_ARGS:-}
