# How the switch works inside

Notes on TL-SG1024DE v7.0, stock firmware 1.0.0 Build 20230616 (Realtek RTL8382M).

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

## Bootloader

Runs the image at 0x8000 if its length and flag bit 0 look sane, **without checking its CRC**. Otherwise it
CRC-checks the uploaded copy at 0x100000 and restores from it. An image that crashes at startup is therefore
not recovered: keep new code out of the startup path.

It copies the header first, so **losing power during that copy also leaves a dead switch** (about a minute after
every upload; reproduced in the emulator, `cut-during-copy-is-fatal`). Losing power during the upload is harmless.

[UPDATES.md](UPDATES.md) describes how builds 3 and up avoid both problems.

## Reading the flash (build 1)

Two login-protected help pages return raw flash instead of help text:
`/help/IpSettingHelpRpm.htm` gives 0x0..0x8000 (bootloader) and
`/help/UserAccountHelpRpm.htm` gives 0x1F0000..0x200000 (signature and settings, including the password).

`tools/dump.sh` saves both to `backup/`. The emulator needs them.

## Crashes in TP-Link's web server

Found while fixing build 4, reproduced in the emulator with the stock firmware (the first one) and fixed in build 5. None needs a login; the stock firmware freezes until it is unplugged.

- A POST without `Content-Type`. Browsers leave it out when the body is empty.
- A `multipart` upload without a boundary.
- A login request without a user name, password or `logon` field.

The list of request parameters has 80 entries and no size limit. 300 parameters did no visible harm in the emulator; build 7 no longer fills the list. `tools/test_requests.py` sends all of these.
