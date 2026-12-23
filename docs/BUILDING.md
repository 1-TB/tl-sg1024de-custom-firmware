# Build it yourself

Needs Linux, Python 3 and [uv](https://docs.astral.sh/uv/). Save the image from
[TP-Link's download](https://www.tp-link.com/us/support/download/tl-sg1024de/v7/#Firmware) (1.0.0 Build 20230616) as `stock/stock.bin`.

    uv venv && uv pip install -r requirements.txt
    .venv/bin/python tools/build3.py 11         # build/build11.bin; creates api.key on the first run
    .venv/bin/python tools/make_release.py 11   # the installer: dist/tl-sg1024de-installer.pyz

Every image contains your key: never publish one. The installer contains neither a key nor TP-Link's code.

`src/` is the code added to the firmware, `web/` the web manager, `emu/` the [emulator](EMULATOR.md), `tools/` everything else.

## Install without the installer

Copy `.env.example` to `.env` and enter the address and password. `api.key` must be the one the switch uses.

    tools/preflight.sh                                      # first installation: checks and a settings backup
    tools/flash.sh build/build11.bin $(sha256sum < build/build11.bin | cut -d' ' -f1)

    tools/update.py promote                                 # later: keep the running version as the one to fall back to
    tools/update.py send build/build12.bin
    tools/update.py confirm                                 # within 10 minutes

## Going back to TP-Link's firmware

    .venv/bin/python tools/build3.py 11 stock               # our version with TP-Link's pages still in it
    tools/update.py send build/build11-stock.bin
    tools/update.py confirm

Then upload TP-Link's file on its own firmware page. This way has been tested in the emulator only.

## A dump for the emulator

The emulator needs the bootloader and settings of your own switch: install build 1 (`tools/build.py`) from TP-Link's firmware with `tools/flash.sh`, then run
`tools/dump.sh`. The dump contains the switch's password.
