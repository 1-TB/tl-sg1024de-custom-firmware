set -u; cd "$(dirname "$0")/.."; umask 077; t() { echo "$(date +%T) $*"; }
IMG=$1; WANT=$2; mkdir -p build   # First installation through TP-Link's page. usage: flash.sh <image> <sha256>. Uploads once, never retries.
[ "$(sha256sum < $IMG | cut -d' ' -f1)" = "$WANT" ] || { t 'image hash mismatch, nothing sent'; exit 1; }
. tools/switch.sh
login || { t 'login failed, nothing sent'; exit 1; }
yes JUNK | tr -d "\n" | head -c 20480 > build/junk.bin   # the switch refuses this, which shows that uploads get through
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
api() { curl -s -m 5 "$B/api/v1/hello" | grep -q '"nonce"'; }   # builds 3 and up; from build 7 on there is no login page any more
for i in $(seq 10); do { api || login; } && break; sleep 3; done || true
if api; then t 'the new firmware answers: open the switch address in a browser and enter the key from api.key'; elif login; then t 'login ok'; else t 'NO ANSWER from the web server after flash'; exit 3; fi
t finished
