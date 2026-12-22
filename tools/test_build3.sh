#!/bin/bash
# API and browser tests of build/build6.bin (updates: build 3 to 4) in ten emulators at once, about 50 s. First time: (cd tools/ui-test && bun install)
cd "$(dirname "$0")/.."; O=$(mktemp -d); trap 'rm -rf "$O"' EXIT; (cd emu && cargo build -q --release) || exit 1
for v in 3 4 6 '4 crash' '4 short'; do .venv/bin/python tools/build3.py $v > $O/build.log 2>&1 || { tail -5 $O/build.log; exit 1; }; tail -1 $O/build.log; done
run() { ( export EMU_DIR=$O/$1 EMU_LOG=$O/$1.log PORT=$2 SWITCH_URL=http://127.0.0.1:$2 MINSN=5600 EMU_ARGS="--link 104d --mac 668,02:11:22:33:44:55,3,1 --mac 8193,02:aa:bb:cc:dd:ee,0,1"
  timeout 58 tools/emu.sh ${IMG:-build/build6.bin} > $O/$1.log 2>&1 & E=$!; for _ in $(seq 30); do sleep 0.5; curl -s -m 2 -o /dev/null $SWITCH_URL/api/v1/hello && break; done
  eval "$3" 2>&1 | cut -c1-300 | sed "s/^/$1: /"; kill $E ) & }
run api 8051 'timeout 30 python3 tools/test_api.py'
run requests 8059 'timeout 50 python3 tools/test_requests.py'
run features 8060 'timeout 50 python3 tools/test_features.py'
run write 8053 'timeout 50 python3 tools/test_write.py'
ERASE_CONFIG=1 run blank-settings 8054 'python3 tools/api.py system | grep -q TL-SG1024DE && grep -aq "Restoring factory" $EMU_LOG && echo "PASS  boots with factory settings" || echo "FAIL  boots with factory settings"; sleep 6; grep -aq "reset 1" $EMU_LOG && echo "FAIL  stays up" || echo "PASS  stays up"'
run ui 8052 'timeout 52 bun tools/ui-test/ui.mjs ${SHOTS:-$O}'
for t in good:8055 crash:8056 unconfirmed:8057; do IMG=build/build3.bin run update-${t%:*} ${t#*:} "timeout 55 python3 tools/test_update.py ${t%:*}"; done
IMG=build/build4-crash.bin run crash-record 8058 'timeout 45 python3 tools/test_update.py record'
wait
