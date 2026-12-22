#!/bin/bash
# End-to-end tests in the emulator: real bootloader, real settings, real HTTP. usage: emu_e2e.sh [image to upload]. Never touches the real switch.
cd "$(dirname "$0")/.."; NEW=${1:-build/build2.bin}; O=$(mktemp -d); trap 'rm -rf "$O"' EXIT; (cd emu && cargo build -q --release) || exit 1
M='--mac 668,02:11:22:33:44:55,18,1 --mac 8193,02:aa:bb:cc:dd:ee,0,150'
# name, port, starting image, extra emulator arguments, commands
run() { ( export EMU_DIR=$O/$1 PORT=$2 EMU_ARGS="$4" MINSN=${6:-5500}; timeout 58 tools/emu.sh "$3" > $O/$1.log 2>&1 & E=$!
  export SWITCH_URL=http://127.0.0.1:$2; . tools/switch.sh
  saw() { for _ in $(seq 80); do grep -aqE "$1" $L && return 0; sleep 0.4; done; echo "never saw: $1"; return 1; }; L=$O/$1.log
  up() { for _ in $(seq 40); do curl -s -m 1 -o /dev/null $B/ && return 0; sleep 0.5; done; return 1; }
  flash() { c -m 40 -o $O/$$.up -F "firmware=@${UP:-$NEW};type=application/octet-stream" "$B/httpupg.cgi?cmd=fw_upgrade"; }
  macs() { c -m 9 "$B/MacTableRpm.htm?p=0"; c -m 9 "$B/MacTableRpm.htm?p=8"; }
  if ( eval "$5" ) > $O/$1.out 2>&1; then echo "PASS  $1"; else echo "FAIL  $1"; tail -5 $O/$1.out; grep -aE '^\[|---|Err|recover' $O/$1.log | cut -c1-200 | tail -8; fi
  kill $E 2>/dev/null; wait $E 2>/dev/null ) & }
has_macs='macs | tee /dev/stderr | grep -q "02:11:22:33:44:55 0000 18 3 00 029c 001" && macs | grep -q "02:aa:bb:cc:dd:ee 0000 00 3 00 2001 096"'
run stock-login        8041 stock/stock.bin '' 'up && login && c -m 8 $B/SystemInfoRpm.htm | grep -aq "Build 20230616"'
run wrong-password     8042 "$NEW" "$M" 'up && printf wrong > $J.pw && ! login && macs | grep -aq logonInfo'
run mac-table          8043 "$NEW" "$M" "up && login && $has_macs"
run upload-and-reboot  8044 stock/stock.bin "$M" "up && login && flash; saw 'reset 1' && saw 'recover done' && up && login && $has_macs"
run cut-during-upload  8045 stock/stock.bin "$M --cut 400000" 'up && login && { flash & } ; saw "reset 1" && up && login && ! macs | grep -aq "^end"'
run cut-during-erase   8046 stock/stock.bin "$M --cut 1016400" "up && login && flash; saw 'reset 2' && saw 'recover done' && up && login && $has_macs"
# Known limit of TP-Link's bootloader: it copies the header first and later trusts it. Build 2 dies from this, build 3 and up start over.
UP=build/build2.bin run cut-during-copy-is-fatal-for-build-2 8047 stock/stock.bin "--cut 1300000" 'up && login && flash; saw "reset 2" && saw "stopped: (executing|unknown)|crash at"'
if [ "$NEW" != build/build2.bin ]; then
run cut-during-copy    8049 build/build2.bin "$M --cut 1300000" "up && login && flash; saw 'reset 2' && up && login && $has_macs"
UP=stock/stock.bin run back-to-stock 8050 "$NEW" "$M" 'up && login && flash; saw "reset 1" && saw "recover done" && up && login && ! macs | grep -aq "^end" && ! curl -s -m 3 $B/api/v1/hello | grep -q nonce'
fi
run idle-stays-up      8048 "$NEW" '' 'up && login && sleep 12 && login && ! grep -aq "reset 1" $L'
wait; [ -n "${KEEP:-}" ] && cp $O/*.log "$KEEP"/
