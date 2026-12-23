# Checks before the first installation, with TP-Link's firmware still running; saves a settings backup.
set -u; mkdir -p "$(dirname "$0")/../backup"; cd "$(dirname "$0")/.."; . tools/switch.sh; umask 077
login && echo 'login ok' || { echo 'login FAILED'; exit 1; }
c -m 8 $B/SystemInfoRpm.htm | grep -aoE 'TL-SG1024DE [0-9.]+|1\.0\.0 Build [0-9]+ Rel\.[0-9]+|([0-9A-F]{2}[:-]){5}[0-9A-F]{2}' | sort -u
c -m 15 -o backup/config-before.cfg $B/config_back.cgi; echo "config backup: $(stat -c %s backup/config-before.cfg) bytes, starts $(head -c 4 backup/config-before.cfg | xxd -p)"
c -m 8 -o backup/iphelp-before.htm $B/help/IpSettingHelpRpm.htm; echo "stock help page: $(stat -c %s backup/iphelp-before.htm) bytes"
c -m 8 $B/fwupgradephase0.htm | grep -aoE 'action="?/httpupg[^ ]*|name=firmware|function [a-zA-Z_]+\(' | sort -u
curl -sS -m 6 -o /dev/null -w 'help page without login: %{size_download} bytes\n' $B/help/IpSettingHelpRpm.htm
