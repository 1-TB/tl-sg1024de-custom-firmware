cd "$(dirname "$0")/.."; . tools/switch.sh; umask 077; login || { echo 'login failed'; exit 1; }
for f in IpSettingHelpRpm:000000-boot UserAccountHelpRpm:1f0000-nv; do c -m 30 -o build/again $B/help/${f%:*}.htm; cmp build/again backup/flash-${f#*:}.bin && echo "${f#*:} repeatable"; done; rm -f build/again
c -m 8 $B/SystemInfoRpm.htm | grep -aoE '1\.0\.0 Build 2023[0-9]+ Rel\.[0-9]+|A8:6E[0-9A-F:]+' | sort -u
