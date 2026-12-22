# Fetches the MAC table slice by slice (build 2 firmware) and prints it with timings.
set -u; cd "$(dirname "$0")/.."; . tools/switch.sh; login || { echo 'login failed'; exit 1; }
for p in 0 1 2 3 4 5 6 7 8; do c -m 20 -o build/mt$p.htm -w "slice $p: http %{http_code} %{size_download} bytes %{time_total}s\n" "$B/MacTableRpm.htm?p=$p" || exit 1; done
echo 'mac               vid  pt a fl slot fid'; cat build/mt?.htm | grep -aE '^([0-9a-f]{2}:){5}|^end'
