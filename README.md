# Custom firmware for the TP-Link TL-SG1024DE v7

New web manager, a signed API and safe updates for a 24-port switch whose last official firmware is from 2023.
It patches TP-Link's firmware instead of replacing it: the switching itself stays stock.

![A port in the web manager: live traffic, VLANs, settings and packet counters](docs/port.png)

> [!WARNING]
> **You can brick your switch.** This works only on **hardware version 7.0** with firmware **1.0.0 Build 20230616**, and has run on one switch so far.
> Recovering from a failed first installation needs an SPI programmer. It is not made or supported by TP-Link and comes without any warranty.

## What you get

- **Web manager** with a live port panel, traffic graphs, packet and error counters, connected devices (MAC table), a VLAN grid, backup and restore.
- **[JSON API](docs/API.md)** for everything the web manager does, signed with a key that is never sent.
- **Automatic undo:** a change that cuts you off reverts by itself unless you confirm it.
- **[Safe updates](docs/UPDATES.md):** a new version gets a trial start. If it crashes or nobody confirms it, the previous one comes back.
- **Fewer open doors:** TP-Link's pages, the Easy Smart protocol (UDP 29808) and the TDDP service are gone.
- Also: MAC table, restarting a port on a timer, cable test, crash records, uptime.

![VLANs as a grid of ports](docs/vlans.png)

What it does not have: HTTPS. Requests are signed, but someone on the same network can read the answers and could alter the page. Keep it in a management network.
TP-Link's Easy Smart utility and libraries such as [tplink-escp](https://www.npmjs.com/package/tplink-escp) no longer find the switch.

## Build it

TP-Link's firmware is not included. You need Linux, Python 3 and [uv](https://docs.astral.sh/uv/).

1. Download firmware **1.0.0 Build 20230616** for **TL-SG1024DE V7** from TP-Link's support site, unpack it and save the image as `stock/stock.bin`.
   The build checks its SHA-256 and refuses any other file.
2. Build:

       uv venv && uv pip install -r requirements.txt
       .venv/bin/python tools/build3.py 10

This writes `build/build10.bin` and creates `api.key` on the first run.

> [!IMPORTANT]
> **Back up `api.key`.** It is the only way into the switch. It is also inside every image you build, so never publish an image.

## Try it first

The [emulator](docs/EMULATOR.md) runs the real bootloader and firmware on your computer. It needs a dump of your own switch: install build 1
(`tools/build.py`) as described below, then run `tools/dump.sh`. Needs Rust and `passt`.

    tools/emu.sh build/build10.bin      # then open http://127.0.0.1:8027

## Install it

Copy `.env.example` to `.env` and enter the switch's address and password. The whole network behind the switch is offline for about a minute.

    tools/preflight.sh                                                    # login works, version is right, settings backup
    tools/flash.sh build/build10.bin $(sha256sum < build/build10.bin | cut -d' ' -f1)

**Do not cut the power for two minutes.** Then open the switch's address in a browser and enter the key from `api.key`.
Later versions go in through the API and can be undone:

    tools/update.py promote               # keep the running version as the one to fall back to
    tools/update.py send build/build11.bin
    tools/update.py confirm               # within 10 minutes

To go back to TP-Link's firmware, install the `stock` variant (`tools/build3.py 10 stock`) with `tools/update.py`, then upload TP-Link's file on its update page.

## More

- [API](docs/API.md), [updates](docs/UPDATES.md), [emulator and tests](docs/EMULATOR.md), [how the switch works inside](docs/INTERNALS.md), [changelog](CHANGELOG.md)
- `src/` is the code added to the firmware, `web/` the web manager, `emu/` the emulator, `tools/` everything to build, install and test.

[MIT license](LICENSE), for the code in this repository. TP-Link's firmware belongs to TP-Link. TP-Link is a trademark of its owner; this project is not affiliated with it.
