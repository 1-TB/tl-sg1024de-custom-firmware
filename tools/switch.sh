# source me: login-protected web access to the switch. Password comes from the bridge's .env and is never printed.
[ -f .env ] && . ./.env   # SWITCH_HOST: address of the real switch
B=${SWITCH_URL:-http://${SWITCH_HOST:?set it in .env}}; J=$(mktemp); chmod 600 $J; trap 'rm -f $J $J.pw' EXIT
( umask 077; sed -n "s/^SWITCH_PASSWORD='\(.*\)'$/\1/p" ~/Projects/tplink-unifi-bridge/.env | tr -d '\n' > $J.pw )
c() { curl -sS -A Mozilla/5.0 -e $B/ -b $J -c $J -H 'Expect:' "$@"; }
login() { rm -f $J; c -m 8 -o /dev/null --data-urlencode username=admin --data-urlencode password@$J.pw -d 'cpassword=&logon=Login' $B/logon.cgi && c -m 8 $B/ | grep -q Menu.htm; }
