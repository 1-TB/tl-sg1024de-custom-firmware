set -u; cd "$(dirname "$0")/.."; umask 077; t() { echo "$(date +%T) $*"; }
IMG=build/build1-dump.bin
[ "$(sha256sum < $IMG | cut -d' ' -f1)" = 430976fd885c9327d5254a430534b3330f092de33cb7f46adc376c35028615b8 ] || { t 'image hash mismatch, nothing sent'; exit 1; }
. tools/switch.sh
login || { t 'login failed, nothing sent'; exit 1; }
c -m 20 -o build/probe.htm -F "firmware=@build/junk.bin;filename=x.bin" "$B/httpupg.cgi?cmd=fw_upgrade"
grep -aq 'Image error' build/probe.htm && ! grep -aq logonInfo build/probe.htm || { t 'session probe FAILED, nothing sent'; exit 1; }
t 'session probe ok, uploading'
c -m 180 -o build/upload-response.htm -w 'upload http %{http_code}, sent %{size_upload} bytes in %{time_total}s\n' -F "firmware=@$IMG;type=application/octet-stream" "$B/httpupg.cgi?cmd=fw_upgrade"
t "curl exit $?"; grep -aoiE 'fail[a-z ]*|success[a-z]*|invalid[a-z ]*|reboot[a-z]*' build/upload-response.htm | sort | uniq -c
grep -aq logonInfo build/upload-response.htm && { t 'upload rejected (login page), FAILED, nothing flashed'; exit 1; }
sleep 5; up=0
for i in $(seq 40); do ping -c1 -W1 $SWITCH_HOST >/dev/null 2>&1 || { t 'switch went down (restarting)'; break; }; sleep 1; done
for i in $(seq 240); do if ping -c1 -W1 $SWITCH_HOST >/dev/null 2>&1; then up=$((up+1)); [ $up -ge 5 ] && break; else [ $up -gt 0 ] && t 'went down'; up=0; fi; sleep 1; done
[ $up -ge 5 ] && t 'switch answers ping' || { t 'SWITCH NOT ANSWERING'; exit 2; }
for i in $(seq 10); do login && break; sleep 3; done || true
login && t 'login ok' || { t 'LOGIN FAILED after flash'; exit 3; }
c -m 60 -o backup/flash-000000-boot.bin $B/help/IpSettingHelpRpm.htm; t "boot region $(stat -c %s backup/flash-000000-boot.bin) bytes (want 32768)"
c -m 60 -o backup/flash-1f0000-nv.bin $B/help/UserAccountHelpRpm.htm; t "signature+settings $(stat -c %s backup/flash-1f0000-nv.bin) bytes (want 65536)"
t finished
