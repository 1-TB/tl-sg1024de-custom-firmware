# tplink-sg1024de-firmware

Patches for the TL-SG1024DE v7.0 (Realtek RTL838x) stock firmware.

## Image format

| Offset | Size | Field |
|---|---|---|
| 0x0 | 4 | CRC32 (zlib) of bytes 0x10..0xF7000 |
| 0x4 | 4 | length of file minus 16 |
| 0x8 | 4 | flags, `1DFFFFFF` (top byte is a PHY compatibility mask) |
| 0xC | 4 | magic `24444507` |
| 0x10 | | MIPS32 big-endian code, runs in place at 0xBFC08010 |

There is no signature. Flash is 2 MB, mapped at 0xB4000000: bootloader 0x0, running image 0x8000,
uploaded image 0x100000, device signature 0x1FC006, settings 0x1FE000.

## Build 1: flash dump

Two login-protected help pages return raw flash instead of help text:
`/help/IpSettingHelpRpm.htm` gives 0x0..0x8000 (bootloader) and
`/help/UserAccountHelpRpm.htm` gives 0x1F0000..0x200000 (signature and settings, including the password).

Its dumps are in `backup/` (copy in `~/Projects/_archive/tplink-switch-backup/`). Do not run
`tools/flash_and_dump.sh` again: it overwrites them. Use `tools/flash.sh` for everything else.

## Build 2: MAC table (on the switch since 2026-12-22)

- `/MacTableRpm.htm?p=N` (login required) lists learned unicast MACs. N = 0..7 are 1024 hash slots each, 8 is
  the overflow area. `tools/mactable.sh` fetches all nine. Without `p` it scans everything in one go.
- Hardware port + 1 = front-panel port (checked live on 7 ports). The `vid` column is 0 on this switch;
  `fid` is 001 for every entry, probably the VLAN. Unconfirmed until a second VLAN exists.
- Each slice takes about 0.86 s and blocks the switch's management CPU meanwhile (pings to it rose to 0.8 s).
- TDDP (UDP 1040, accepts MAC/signature writes) is no longer started. Verified in the image only: the switch
  sends no ICMP for closed ports, so a probe cannot tell.
- It replaces the IP-setting help page, so that help link is dead. `src/mactable.c`, `tools/build2.py`.
- Tests: `tools/emu_build2.py` (page), `tools/emu_upload.py build/build2.bin` (the upload itself).

## Bootloader (from the dump)

Runs the image at 0x8000 if its length and flag bit 0 look sane, **without checking its CRC**. Otherwise it
CRC-checks the uploaded copy at 0x100000 and restores from it. An image that crashes at startup is therefore
not recovered: keep new code out of the startup path.

It copies the header first, so **losing power during that copy also leaves a dead switch** (about a minute after
every upload; reproduced in the emulator, `cut-during-copy-is-fatal`). Losing power during the upload is harmless.

## Build 3: API and web manager (on the real switch since 2026-12-22; API updates work there too; build 5 runs since then, web manager changes work; builds 3 and 4 restart on every change)

`tools/build3.py` adds a signed JSON API with automatic undo ([docs/API.md](docs/API.md)) and a new web manager at `/ui`
(`web/index.html`, which also works opened from disk) to build 2. The stock pages stay. It creates `api.key` on first use.

    EMU_ARGS="--link 104d" tools/emu.sh build/build3.bin    # then open http://127.0.0.1:8027/ui
    tools/test_build3.sh                                    # API, signing, browser and update tests
    tools/test_powercut.py                                  # power loss at any point of an install or update

It also brings its own updater with a trial start and automatic return to the last good version: [docs/UPDATES.md](docs/UPDATES.md).

## Emulator

`emu/` is a MIPS and RTL8382 emulator in Rust. It runs the real bootloader and unmodified firmware images.

    tools/emu.sh                    # stock firmware, web page on http://127.0.0.1:8027 after about 6 s
    tools/emu.sh build/build2.bin   # another image; settings persist until --fresh or a new image
    tools/emu_e2e.sh [image]        # end-to-end tests in about 20 s, never touches the real switch

Extra options go in `EMU_ARGS`: `--mac SLOT,MAC,HWPORT,VLAN`, `--cut N` (power cut after N flash operations),
`--link HEXMASK` (linked ports, with rising counters), `--trace` (chip registers), `--log-packets`, `--watch ADDR`. It needs the dumps in `backup/`, so it uses the real
password. It has its own network through `passt` and is reachable from this computer only.

Modelled: CPU, RAM, flash commands, serial, timers, interrupts, port-chip access, internal tables, packet DMA, reset.
Not modelled: traffic between ports, MAC learning, port counters, real flash timing, ESCP from the host (UDP is not
forwarded). One link (port 1) is up. The device signature check is answered by the emulator, because it depends on
the real flash chip's unique ID. Unknown chip registers just read back what was written, so a test that passes here
still needs a check on the real switch.

## Crashes in TP-Link's web server

Found while fixing build 4, reproduced in the emulator with the stock firmware (the first one) and fixed in build 5. None needs a login; the stock firmware freezes until it is unplugged.

- A POST without `Content-Type`. Browsers leave it out when the body is empty.
- A `multipart` upload without a boundary.
- A login request without a user name, password or `logon` field.

Still open: the list of request parameters seems to have no size limit in the code. 300 parameters did no visible harm in the emulator. `tools/test_requests.py` sends all of these.

## Build 6: the other settings (on the switch since 2026-12-22)

Name, port LEDs, loop prevention, IGMP snooping, mirroring, link groups, QoS mode, priority, speed and storm limits, and a
cable test, in the API ([docs/API.md](docs/API.md)) and the web manager. The page shows "Working…" during a change.

- Tests: `tools/test_features.py` compares each setting with the stock pages, then checks refusals, undo and saving.
- On the real switch only the cable test has been run: 3.5 s, port 20 without link gave all pairs open at 1.38 m. Either a loose
  cable or a fixed offset; compare with a cable of known length. The emulator has no cable hardware.
- Changing the other new settings is tested in the emulator only.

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
- Tests: `tools/test_build3.sh 1` compares with the stock pages, `2` tests the image itself. `tools/test_address.py` moves the
  address; `EMU_ALIAS` lets the emulator follow it.
- Space: `tools/build3.py` prints what is left, `tools/sizes.py` where it goes.

## Build 8: restart a port (on the switch since 2026-12-22)

- "Restart port" in the web manager, `port/cycle` in the API: off for 1 to 60 s (default 5), then on again, timed by the switch.
- It calls only the hardware half of the stock on/off function (0xBFC27538, power bit in register 0xA104 + 4 * port). The stored
  setting stays on, so nothing is written to flash and any restart ends the cycle. The emulator now drops the link on that bit.
- Known issue: on the real switch a 5 s cycle of a linked port was still off after 25 s while the bridge read the MAC table and a script
  polled `ports`. The port came back afterwards. Likely cause, not proven: the stock one-second routine (0xBFC37B28) is one entry in the
  main loop's timer table (0xBFC2E19C), and seconds are lost while requests keep the loop busy (`ports` takes about 0.9 s there). The undo
  timer would stretch the same way. The emulator answers faster and does not show it (6.1 s). Fix idea: measure with a hardware timer.
