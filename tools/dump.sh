# Saves the bootloader and the settings area of a switch that runs build 1 (tools/build.py) to backup/. The emulator needs them.
# They contain the switch's password and unique signature: never publish them. Existing dumps are compared, never overwritten.
set -u; cd "$(dirname "$0")/.."; umask 077; mkdir -p backup; . tools/switch.sh; login || { echo 'login failed'; exit 1; }
for f in IpSettingHelpRpm:000000-boot:32768 UserAccountHelpRpm:1f0000-nv:65536; do IFS=: read -r page name size <<< "$f"; new=backup/$name.new; out=backup/flash-$name.bin
  c -m 60 -o $new $B/help/$page.htm; [ "$(stat -c %s $new)" = $size ] || { echo "$name: wrong size; does the switch run build 1?"; rm -f $new; exit 1; }
  if [ -f $out ]; then cmp $new $out && echo "$out is the same"; rm -f $new; else mv $new $out; echo "saved $out; run this again to compare"; fi; done
