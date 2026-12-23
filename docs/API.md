# Switch API, version 1

Reads are `GET /api/v1/<call>`, changes are `POST` with an empty body, both on port 80. Answers are JSON with status 200; failures have an `error` field.

| Call | Answer |
|---|---|
| `hello` | API version, model and the current `nonce`. The only call without a signature. |
| `system` | Name, MAC, addresses, firmware, `uptime` in seconds |
| `ports` | Per port: state, link, speed, port VLAN, byte, packet and discard counters. `rxErrors` adds up checksum errors, fragments and jabbers. `hw` is the chip's port number. |
| `counters?port=1..24` | Error, collision and pause counters of one port. `rxSizes` and `txSizes` count packets by size: up to 64, 127, 255, 511, 1023, 1518 bytes, and larger. |
| `vlans` | 802.1Q VLANs; `members` and `tagged` are bit masks, bit 0 = port 1 |
| `macs?p=0..8` | One ninth of the MAC table. Match `hw` with `ports`. On the real switch a page takes about 0.9 s. |
| `features` | LEDs, loop prevention, IGMP, mirroring, link groups, QoS mode; per port priority, limits and storm control |

## Changes

| Call | Parameters |
|---|---|
| `port` | `port=1..24` and any of `enabled=0/1`, `speed=auto/1000/100full/100half/10full/10half`, `flowControl=0/1` (only with auto or 1000) |
| `vlan/mode` | `on=0/1`: 802.1Q VLANs. Turning them off removes all VLANs. |
| `vlan` | `id`, `name` (1 to 14 letters, digits, `-`, `_`), `members`, `tagged` (hex port masks). Adds or replaces a VLAN. |
| `pvid` | `port`, `id`: VLAN for untagged traffic coming in. The port must be a member. |
| `vlan/delete` | `id`. Ports that used it as their own VLAN go back to VLAN 1. |
| `name` | `name`: 1 to 32 letters, digits, `-`, `_`, `.` |
| `led`, `loop` | `on=0/1`: port LEDs, loop prevention |
| `igmp` | `on=0/1` and/or `suppress=0/1` (report suppression) |
| `mirror` | `to=1..24`, `in`, `out` (hex port masks): copies their traffic to port `to`. `to=0` turns it off. |
| `group` | `id=1..8`, `ports` (hex mask, 2 to 4 ports, 0 removes it): static link group. The ports need the same speed, flow control and VLANs. |
| `qos` | `mode=0/1/2`: by port, 802.1P, DSCP and 802.1P |
| `priority` | `ports` (hex mask), `level=1..4` |
| `limit` | `ports`, `in`, `out` in kbps, 0 = no limit. The switch rounds to steps of 64. |
| `storm` | `ports`, `types` (1 unknown unicast + 2 multicast + 4 broadcast), `rate` in kbps, both 0 = off |
| `port/cycle` | `port`, `seconds` (1 to 60, default 5): turns the port off and on again, so the device behind it sees its cable unplugged. The switch does it alone, so it is safe for the port you are connected through. Changes no settings and starts no timer; a restart ends it. One port at a time; `ports` shows its number as `cycling`, otherwise 0. |
| `cable` | `port`: tests the cable, up to 3 s, interrupts the link. Answers per pair `state` and length in `cm`. Changes no settings and starts no timer. |
| `ip` | `dhcp=1`, or `dhcp=0` with `address`, `mask`, `gateway` (0.0.0.0 = none). Takes effect after about 3 s; `save` is refused until then. Use a long `undo` and send `save` to the new address. |
| `reset` | `erase=1`: factory settings and restart, at once and without undo. The API key stays. |
| `save` | Keeps all changes: writes the settings to flash once |
| `restart` | Restarts the switch, which drops unsaved changes |

**A change works at once but is not saved.** It starts a timer (`undo=5..600` seconds, default 60; every change restarts
it). Without a `save` in time, the switch restarts with its last saved settings, so a change that cuts you off undoes
itself. The restart interrupts the whole network for about a minute. `undoIn` shows the seconds left.

While the timer runs, nothing is written to flash, including changes made on the stock pages. TP-Link's own setters
write flash on every change; `save_hook` in `src/api.c` holds that back.

A port can have a limit in or a storm limit, not both: TP-Link's setters silently clear the other one, so the API
refuses it. `priority`, `limit` and `storm` always change a whole link group.

## Signing

1. Get `nonce` from `hello`. Pick a random client ID (16 lowercase hex digits) and a counter that starts at 1.
2. URL = `/api/v1/<call>?<parameters>&c=<client ID>&n=<counter, 8 hex digits>`
3. Signature = HMAC-SHA256(key, `<method> <URL>\n<nonce>`), in lowercase hex. Append `&s=<signature>`.
4. Raise the counter for every request. One client must send its requests one after another.
5. On `"error":"unauthorized"` take the `nonce` from that answer and try once more. A second refusal means a wrong key.

The nonce changes when the switch restarts and when more than 8 clients have used it. `tools/api.py` is a complete client.

## Limits

- Requests are authenticated; nothing is encrypted. Anyone who can capture the traffic can read the answers, and
  someone who can alter it can fake answers, take over a request they block, or change the web manager page.
- The key is inside the firmware image. `api.key` and `build/build3.bin` are secrets, and the stock updater sends the
  image unencrypted. A new key needs a new image.
- State lives in RAM above the stack (0xBF01FA00). In the emulator the stock firmware never touches it; not yet confirmed on the switch.

Firmware updates: [UPDATES.md](UPDATES.md).
