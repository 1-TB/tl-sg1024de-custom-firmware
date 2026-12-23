# Updates that cannot kill the switch (build 3 and up)

Checked in the emulator with the real bootloader. Build 3 was installed on a real switch through TP-Link's page on 2026-12-22 (about 66 s offline).
Build 4 followed the same day through the API updater, with a trial start and confirmation (36 s offline). Builds 5 to 10 went the same way. A rollback has only run in the emulator.

**The problem.** TP-Link's bootloader starts whatever has a valid header, and restores the spare slot by copying it byte by
byte, header first. A power cut during that copy (about a million one-byte writes) leaves a dead switch. A new version that crashes is never undone.

**The loader** (`src/loader.c`, in the first 4 KB of the image) runs before the firmware on every start.

- The header claims the image is 4 KB long, so the bootloader copies only the loader. The loader installs the rest from the
  spare slot, and starts over if interrupted. This also protects an installation through TP-Link's own update page.
- The first instructions check that the 4 KB are complete and otherwise make the bootloader copy again. What stays fatal is
  a power cut while the bootloader writes 90 specific bytes (offsets 6 to 95). A normal update never gets there.
- A new version gets one trial start. Any restart before `update/confirm` (crash, power cut, or 10 minutes without
  confirmation) brings back the known-good version from the spare slot. A version that hangs without crashing needs a power cycle.
- A crash restarts the switch. The stock firmware hangs instead. From build 4 on, `tools/crash.py` shows what crashed (kept in RAM until power-off or a rollback).

**An update** sends only the changed 4 KB blocks, 23 at most, into a blank area of the running image. The loader checks them,
invalidates the header, writes the blocks, checks the CRC of the whole image and writes the new header last.

    tools/update.py send build/build4.bin
    tools/update.py confirm       # it works, keep it
    tools/update.py promote       # make it the new known-good version, once you trust it

| Call | |
|---|---|
| `GET update` | state (`confirmed`, `trial`, `refused`), seconds left, running and known-good image |
| `GET update/blocks?page=0..13` | CRC32 of 16 blocks each |
| `POST update/data?slot=&page=&h=` | 256 bytes; body `a=..&b=..&c=..&d=..` in hex, `h` = their SHA-256 |
| `POST update/apply`, `confirm`, `rollback` | |
| `POST update/promote?block=247..0` | copies the running version to the spare slot, block by block |

**Limits.** The API key and the start-up data are in blocks an update cannot change; a new key needs TP-Link's update page.
An installation through that page overwrites the spare slot, so that version has no older one to go back to.
Updates are signed but not encrypted. They never contain the key; an upload through TP-Link's page does.

**Layout** (offsets in the image): loader 0x720, API 0xD2100, web manager 0xA1500, update area 0xDC000 to 0xF4000 (blank),
start-up data 0xF4000, API key 0xF6E00. The state is in header byte 9, see `src/update.h`.

**Tests.** `tools/test_build3.sh` updates over the network, with a crashing and an unconfirmed version.
`tools/test_powercut.py [step]` cuts the power throughout install, update and rollback. `tools/emu_e2e.sh build/build3.bin` uses TP-Link's update page.
