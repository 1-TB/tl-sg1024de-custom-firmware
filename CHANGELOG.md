# Changelog

Builds are numbered images. "On the switch" means installed and checked on a real TL-SG1024DE v7.0.

## Build 11: an installer (tested in the emulator only)

- `tl-sg1024de-installer.pyz` installs and updates the firmware with nothing but Python. It downloads TP-Link's image, applies our changes and
  creates a personal key. `tools/make_release.py` builds it and stops if the key or a piece of TP-Link's code would end up in it.
- The firmware is build 10 with one better label: frames over 1518 bytes are normal with VLAN tags, not "too long".

## Build 10: new web manager (on the switch since 2026-12-22)

- The port panel stays on top and colors ports by link, VLAN or traffic. Below it are the tabs Ports, Devices, VLANs, Settings and System.
- New in it: live traffic graph and packet counters per port, VLANs as a grid of ports, all non-default port settings at a glance, device
  list as CSV, firmware state with keep, copy to the spare slot and go back, uptime and the last crash.
- New in the API: `counters`, `rxErrors` in `ports`, `uptime` in `system`. Counter positions are from OpenWrt's rtl83xx driver.
- The page may now use 52 KB instead of 14: it also replaces the first of TP-Link's old pages. Only TP-Link's page code (0xBFC3FA00 on) reads
  that area, and nothing calls it any more. The `stock` test image keeps those pages and gets a stub instead of the web manager.
- Checked on the real switch: on all linked ports the packet sizes add up to the packet counts. `rxOversize` counts normal full-size packets with a
  VLAN tag (1522 bytes); build 10 calls them "too long", the source already has a better label for the next build.

## Build 9: faster answers, exact timers (on the switch since 2026-12-22)

- Almost all code runs uncached from flash at roughly 2.5 us per instruction, so instruction counts decide the speed. `--profile bfcda100`
  makes the emulator print them per request. Build 8 to 9: address table page 346k to 61k, `ports` 547k to 321k, `system` 58k to 42k.
- On the real switch, build 8 to 9: address table page 0.92 to 0.18 s, `ports` 0.89 to 0.51 s, `features` 0.37 to 0.24 s, `vlans` 0.20 to 0.14 s, `system` 0.17 to 0.13 s.
- What changed: the address table is read directly instead of through five helper calls per entry; port settings are read in place instead of
  copying 300 bytes per value; the first SHA-256 block of both key hashes is computed once per nonce; text output needs fewer instructions.
- Timers (port cycle, undo, trial) use hardware timer 1. The stock one-second routine only gets a flag and the 50 ms interrupt is held back during
  requests, so both lose time. The stock seconds still count as a second trigger, in case timer 1 stands still.
- `cargo build --release --features slow --target-dir target-slow` builds an emulator about as slow as the switch. It reproduces the late
  port of build 8; `tools/test_busy.py` checks the timers under load.
- Not done: running code through the CPU cache. The stock firmware never uses it.

## Build 8: restart a port (on the switch since 2026-12-22)

- "Restart port" in the web manager, `port/cycle` in the API: off for 1 to 60 s (default 5), then on again, timed by the switch.
- It calls only the hardware half of the stock on/off function (0xBFC27538, power bit in register 0xA104 + 4 * port). The stored
  setting stays on, so nothing is written to flash and any restart ends the cycle. The emulator now drops the link on that bit.
- Build 8 loses time while it is busy: a 5 s cycle of a linked port was still off after 25 s on the real switch. Fixed in build 9.

## Build 7: TP-Link's interfaces are gone (on the switch since 2026-12-22)

- The web manager is the start page. Every other address answers 404: TP-Link's pages, login and firmware upload.
- The Easy Smart protocol (UDP 29808, used by TP-Link's utility and `tplink-escp`) gets no socket. Its only protection was
  one fixed RC4 key shared by all these switches. What still listens: HTTP on port 80 and the DHCP client.
- The password in the settings is no longer used for anything. The API key is the only access; losing `api.key` means no access.
- New: switch address, factory reset, and in the web manager backup and restore (a JSON file, replayed through the normal
  changes, so the switch checks every value). The switch address is not part of it.
- The web server's list of request parameters has 80 entries and no limit (stock bug). Both parsers now stay at entry 0.
- `tools/build3.py 7 stock` keeps TP-Link's pages, for the comparison tests and as the way back to them. There is no upload page
  in the normal build, so any other image goes in with `tools/update.py`.
- Tests: `tools/test_build3.sh 1` compares with the stock pages, `2` tests the image itself, `3` the timers and the browser. `tools/test_address.py` moves the
  address; `EMU_ALIAS` lets the emulator follow it.
- Space: `tools/build3.py` prints what is left, `tools/sizes.py` where it goes.

## Build 6: the other settings (on the switch since 2026-12-22)

Name, port LEDs, loop prevention, IGMP snooping, mirroring, link groups, QoS mode, priority, speed and storm limits, and a
cable test, in the API ([docs/API.md](docs/API.md)) and the web manager. The page shows "Working…" during a change.

- Tests: `tools/test_features.py` compares each setting with the stock pages, then checks refusals, undo and saving.
- On the real switch only the cable test has been run: 3.5 s, port 20 without link gave all pairs open at 1.38 m. Either a loose
  cable or a fixed offset; compare with a cable of known length. The emulator has no cable hardware.
- Changing the other new settings is tested in the emulator only.

## Builds 3 to 5: API, web manager and safe updates (on the switch since 2026-12-22)

A signed JSON API with automatic undo ([docs/API.md](docs/API.md)), a web manager at `/ui`, and an updater with a trial start and automatic return
to the last good version ([docs/UPDATES.md](docs/UPDATES.md)). Build 4 records crashes. Build 5 fixes requests that crash the stock web server; in builds 3 and 4
they also hit every change made in the web manager.

## Build 2: MAC table (on the switch since 2026-12-22)

- `/MacTableRpm.htm?p=N` (login required) lists learned unicast MACs. N = 0..7 are 1024 hash slots each, 8 is
  the overflow area. Without `p` it scans everything in one go.
- Hardware port + 1 = front-panel port (checked live on 7 ports). The `vid` column is 0 on this switch;
  `fid` is 001 for every entry, probably the VLAN. Unconfirmed until a second VLAN exists.
- Each slice takes about 0.86 s and blocks the switch's management CPU meanwhile (pings to it rose to 0.8 s).
- TDDP (UDP 1040, accepts MAC/signature writes) is no longer started. Verified in the image only: the switch
  sends no ICMP for closed ports, so a probe cannot tell.
- It replaces the IP-setting help page, so that help link is dead. `src/mactable.c`, `tools/build2.py`.
- Tests: `tools/emu_build2.py` (page), `tools/emu_upload.py build/build2.bin` (the upload itself).

## Build 1: flash dump

Two help pages return raw flash, see [docs/INTERNALS.md](docs/INTERNALS.md).
