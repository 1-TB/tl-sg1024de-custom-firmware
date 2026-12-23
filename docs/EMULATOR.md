# Emulator and tests

`emu/` is a MIPS and RTL8382 emulator in Rust. It runs the real bootloader and unmodified firmware images.

    tools/emu.sh                    # stock firmware, web page on http://127.0.0.1:8027 after about 6 s
    tools/emu.sh build/build2.bin   # another image; settings persist until --fresh or a new image
    tools/emu_e2e.sh [image]        # end-to-end tests in about 20 s, never touches the real switch

Extra options go in `EMU_ARGS`: `--mac SLOT,MAC,HWPORT,VLAN`, `--cut N` (power cut after N flash operations),
`--link HEXMASK` (linked ports, with rising counters), `--trace` (chip registers), `--log-packets`, `--watch ADDR`. It needs the [dumps](BUILDING.md#a-dump-for-the-emulator) in `backup/`, so it uses the real
password. It has its own network through `passt` and is reachable from this computer only.

Modelled: CPU, RAM, flash commands, serial, timers, interrupts, port-chip access, internal tables, packet DMA, reset.
Not modelled: traffic between ports, MAC learning, port counters, real flash timing, ESCP from the host (UDP is not
forwarded). One link (port 1) is up. The device signature check is answered by the emulator, because it depends on
the real flash chip's unique ID. Unknown chip registers just read back what was written, so a test that passes here
still needs a check on the real switch.

## Tests

| | |
|---|---|
| `tools/test_build3.sh 1`, `2`, `3` | 1 builds the images and compares every setting with TP-Link's pages, 2 tests the image, 3 the timers and the web manager in a browser. About a minute each, up to 10 emulators at once. |
| `tools/emu_e2e.sh build/build10-stock.bin` | installation through TP-Link's update page and the way back to stock |
| `tools/test_powercut.py [step]` | power loss during installation, update and rollback |
| `tools/ui-test/firmware.mjs` | the firmware buttons of the web manager; needs a version on trial |

The browser tests need `bun install` in `tools/ui-test` and a Chromium: `bunx playwright-core install chromium-headless-shell`, or `CHROMIUM=/path/to/chrome`.
The comparison with TP-Link's pages needs `SWITCH_PASSWORD` in `.env`: the password in your dump.
Cap the memory of long runs, for example with `systemd-run --user --scope -p MemoryMax=8G`.
