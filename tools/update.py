"""Firmware updates over the API: sends only the changed 4 KB blocks. usage: update.py status | send IMAGE | confirm | promote | rollback   (SWITCH_URL or SWITCH_HOST picks the switch)
After "send" the new version is on trial: "confirm" within 10 minutes, or the switch goes back. "promote" makes the running version the new known-good one."""
import hashlib, os, pathlib, struct, sys, time
import make_update as mu
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent
def ok(r):
    if 'error' in r: raise SystemExit('the switch says: ' + r['error'])
    return r
def data(a, slot, page, part, h=None):
    form = '&'.join(f'{"abcd"[i]}={part[64 * i:64 * i + 64].hex()}' for i in range(4)).encode()
    return a.post('update/data', form, slot=slot, page=page, h=h or hashlib.sha256(part).hexdigest())
def send(a, image, log=print):
    if ok(a.get('update'))['state'] != 'confirmed': raise SystemExit('confirm or roll back the running version first')
    slots = mu.make(image, [int(c, 16) for p in range(14) for c in ok(a.get(f'update/blocks?page={p}'))['crc']])
    if not slots: log('the switch already runs this image'); return False
    log(f'sending {len(slots) - 1} changed blocks')
    for s, d in slots.items():
        for p in range(16):
            part = d[256 * p:256 * p + 256]
            if p and set(part) == {255}: continue
            ok(data(a, s, p, part))
    ok(a.post('update/apply')); return True
def wait(a, seconds=150):
    old, end = a.nonce, time.time() + seconds
    while time.time() < end:
        try:
            if a.raw('/api/v1/hello')['nonce'] != old: return a.get('update')
        except (OSError, ValueError): pass
        time.sleep(0.5)
    raise SystemExit('the switch did not come back')
def promote(a):
    for b in range(247, -1, -1): ok(a.post('update/promote', block=b))
if __name__ == '__main__':
    env = ROOT / '.env'; host = next((l.split('=', 1)[1].strip() for l in env.read_text().splitlines() if l.startswith('SWITCH_HOST=')), '') if env.exists() else ''
    a = Api(os.environ.get('SWITCH_URL', f'http://{host}'), bytes.fromhex((ROOT / 'api.key').read_text())); w = (sys.argv + ['status'])[1]
    if w == 'send':
        img = pathlib.Path(sys.argv[2]).read_bytes()
        if send(a, img):
            r = wait(a); print(r); print('The new version is on trial. Check it, then run: update.py confirm' if r['state'] == 'trial' and int(r['image'], 16) == struct.unpack_from('>I', img)[0] else 'The new version did not start; the known-good one is running.')
    elif w == 'promote': promote(a); print(ok(a.get('update')))
    elif w in ('confirm', 'rollback'): print(ok(a.post('update/' + w)))
    else: print(ok(a.get('update')))
