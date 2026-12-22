# Switch API, version 1 (read-only)

`GET /api/v1/<call>` on port 80. Answers are JSON with status 200; failures have an `error` field.

| Call | Answer |
|---|---|
| `hello` | API version, model and the current `nonce`. The only call without a signature. |
| `system` | Name, MAC, addresses, firmware |
| `ports` | Per port: state, link, speed, port VLAN, byte, packet and discard counters. `hw` is the chip's port number. |
| `vlans` | 802.1Q VLANs; `members` and `tagged` are bit masks, bit 0 = port 1 |
| `macs?p=0..8` | One ninth of the MAC table. Match `hw` with `ports`. On the real switch a page takes about 0.9 s. |

## Signing

1. Get `nonce` from `hello`. Pick a random client ID (16 lowercase hex digits) and a counter that starts at 1.
2. URL = `/api/v1/<call>?<parameters>&c=<client ID>&n=<counter, 8 hex digits>`
3. Signature = HMAC-SHA256(key, `GET <URL>\n<nonce>`), in lowercase hex. Append `&s=<signature>`.
4. Raise the counter for every request. One client must send its requests one after another.
5. On `"error":"unauthorized"` take the `nonce` from that answer and try once more. A second refusal means a wrong key.

The nonce changes when the switch restarts and when more than 8 clients have used it. `tools/api.py` is a complete client.

## Limits

- Requests are authenticated; nothing is encrypted. Anyone who can capture the traffic can read the answers, and
  someone who can alter it can fake answers or change the page served at `/ui`.
- The key is inside the firmware image. `api.key` and `build/build3.bin` are secrets, and the stock updater sends the
  image unencrypted. A new key needs a new image.
- State lives in the top 512 bytes of RAM, above the stack. In the emulator the stock firmware never touches it; not yet confirmed on the switch.
