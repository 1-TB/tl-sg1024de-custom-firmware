#!/bin/bash
# API and browser tests of build/build3.bin in two emulators at once, about 25 s. First time: (cd tools/ui-test && bun install)
cd "$(dirname "$0")/.."; O=$(mktemp -d); trap 'rm -rf "$O"' EXIT; (cd emu && cargo build -q --release) || exit 1; .venv/bin/python tools/build3.py | tail -1 || exit 1
run() { ( export EMU_DIR=$O/$1 PORT=$2 SWITCH_URL=http://127.0.0.1:$2 MINSN=5000 EMU_ARGS="--link 104d --mac 668,02:11:22:33:44:55,3,1 --mac 8193,02:aa:bb:cc:dd:ee,0,1"
  timeout 55 tools/emu.sh build/build3.bin > $O/$1.log 2>&1 & E=$!; for _ in $(seq 30); do sleep 0.5; curl -s -m 2 -o /dev/null $SWITCH_URL/api/v1/hello && break; done
  eval "$3" 2>&1 | cut -c1-300 | sed "s/^/$1: /"; kill $E ) & }
run api 8051 'timeout 30 python3 tools/test_api.py'
run ui 8052 'timeout 40 bun tools/ui-test/ui.mjs $O'
wait
