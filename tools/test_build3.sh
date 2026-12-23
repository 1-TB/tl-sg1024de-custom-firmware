#!/bin/bash
# API and browser tests of build/build10.bin (updates: build 3 to 4) in three batches of up to 10 emulators, about 55 s each: test_build3.sh [1|2|3]; 1 builds the images. First time: (cd tools/ui-test && bun install)
cd "$(dirname "$0")/.."; O=$(mktemp -d); trap 'rm -rf "$O"' EXIT; (cd emu && cargo build -q --release && cargo build -q --release --features slow --target-dir target-slow) || exit 1
if [ "${1:-1}" = 1 ]; then for v in 3 4 10 '10 stock' '4 crash' '4 short'; do .venv/bin/python tools/build3.py $v > $O/build.log 2>&1 || { tail -5 $O/build.log; exit 1; }; tail -1 $O/build.log; done; fi
run() { ( export EMU_DIR=$O/$1 EMU_LOG=$O/$1.log PORT=$2 SWITCH_URL=http://127.0.0.1:$2 MINSN=5600 EMU_ARGS="--link 104d --mac 668,02:11:22:33:44:55,3,1 --mac 8193,02:aa:bb:cc:dd:ee,0,1"
  timeout 58 tools/emu.sh ${IMG:-build/build10.bin} > $O/$1.log 2>&1 & E=$!; for _ in $(seq 30); do sleep 0.5; curl -s -m 2 -o /dev/null $SWITCH_URL/api/v1/hello && break; done
  eval "$3" 2>&1 | cut -c1-300 | sed "s/^/$1: /"; kill $E ) & }
STOCK=build/build10-stock.bin     # the same with TP-Link's pages, to compare with
if [ "${1:-1}" = 1 ]; then      # agreement with TP-Link's pages
IMG=$STOCK run api 8051 'timeout 30 python3 tools/test_api.py'
IMG=$STOCK run features 8060 'timeout 50 python3 tools/test_features.py'
IMG=$STOCK run write 8053 'timeout 50 python3 tools/test_write.py'
IMG=$STOCK run requests-stock 8061 'timeout 50 python3 tools/test_requests.py'
wait; fi
if [ "${1:-2}" = 2 ]; then      # the image itself
run requests 8059 'timeout 50 python3 tools/test_requests.py'
export EMU_ALIAS=10.99.0.27,10.99.0.50; for t in doors:8062 undo:8063 save:8064 reset:8065; do run ${t%:*} ${t#*:} "IMG=build/build10.bin timeout 50 python3 tools/test_address.py ${t%:*}"; done; unset EMU_ALIAS
for t in good:8055 crash:8056 unconfirmed:8057; do IMG=build/build3.bin run update-${t%:*} ${t#*:} "timeout 55 python3 tools/test_update.py ${t%:*}"; done
wait; fi
if [ "${1:-3}" = 3 ]; then      # timers, browser, crash record
ERASE_CONFIG=1 run blank-settings 8054 'python3 tools/api.py system | grep -q TL-SG1024DE && grep -aq "Restoring factory" $EMU_LOG && echo "PASS  boots with factory settings" || echo "FAIL  boots with factory settings"; sleep 6; grep -aq "reset 1" $EMU_LOG && echo "FAIL  stays up" || echo "PASS  stays up"'
run cycle 8066 'timeout 52 python3 tools/test_cycle.py'
STOP_TIMER1=1 run no-timer1 8068 'BUSY=0 timeout 50 python3 tools/test_busy.py'
EMU_BIN=emu/target-slow/release/emu run busy 8067 'timeout 52 python3 tools/test_busy.py'
run ui 8052 'timeout 52 bun tools/ui-test/ui.mjs ${SHOTS:-$O}'
IMG=build/build4-crash.bin run crash-record 8058 'timeout 45 python3 tools/test_update.py record'
wait; fi
