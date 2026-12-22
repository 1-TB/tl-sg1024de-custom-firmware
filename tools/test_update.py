"""Updates over the network against a running emulator. usage: SWITCH_URL=http://127.0.0.1:PORT test_update.py good|crash|unconfirmed|record"""
import hashlib, os, pathlib, sys, time
import make_update as mu, update as up
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
bad = 0; a = Api(B, bytes.fromhex((ROOT / 'api.key').read_text())); img = lambda n: (ROOT / 'build' / n).read_bytes(); crc = lambda d: d[:4].hex()
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info, flush=True)
def until(f, s):
    end = time.time() + s
    while time.time() < end:
        try:
            r = a.get('update')
            if f(r): return r
        except (OSError, ValueError): pass
        time.sleep(0.4)
    return {}
if sys.argv[1] == 'record':                      # runs build4-crash.bin
    import crash
    a.get('update'); old = a.nonce
    try: a.post('crash/now')
    except (OSError, ValueError): pass
    r = until(lambda r: a.nonce != old, 25); t = crash.explain(a.get('crash')); check('confirmed version restarts after a crash and stays', r.get('state') == 'confirmed' and r.get('build') == 4, r)
    check('crash record: ' + ','.join(t.split(',')[:2]), t.startswith('break, last call from bfcd') and 'API step 1' in t and 'stack: bf' in t, t); sys.exit(bad > 0)
three = img('build3.bin'); r = a.get('update'); check('starts confirmed, with itself as known-good', r['state'] == 'confirmed' and r['image'] == r['knownGood'] == crc(three), r)
if sys.argv[1] == 'good':
    four = img('build4.bin'); d = b'x' * 256; h = hashlib.sha256(d).hexdigest()
    check('apply without an update refused', 'error' in a.post('update/apply')); check('wrong body refused', 'error' in up.data(a, 0, 0, b'y' * 256, h)); check('slot 24 refused', 'error' in up.data(a, 24, 0, d))
    check('unsigned update refused', a.raw(f'/api/v1/update/data?slot=0&page=0&h={h}', 'POST', b'a=1').get('error') == 'unauthorized'); check('confirm without a trial refused', 'error' in a.post('update/confirm'))
    a.post('port', port=9, enabled=0); check('no update while settings wait', 'error' in up.data(a, 0, 0, d)); a.post('save')
    t = time.time(); sent = up.send(a, four, lambda *_: 0); r = up.wait(a, 25); check('new version on trial', sent and r['state'] == 'trial' and r['build'] == 4 and r['image'] == crc(four) and r['knownGood'] == crc(three), r)
    check('settings kept', a.get('ports')['ports'][8]['enabled'] == 0); check('no new update during a trial', 'error' in up.data(a, 0, 0, d))
    check('confirm', 'ok' in a.post('update/confirm') and a.get('update')['state'] == 'confirmed'); up.promote(a); r = a.get('update'); check('promote', r['knownGood'] == crc(four) and r['state'] == 'confirmed', r)
    a.post('restart'); r = up.wait(a, 20); check('confirmed version survives a restart', r['state'] == 'confirmed' and r['build'] == 4, r)
else:
    want = crc(img('build4-crash.bin' if sys.argv[1] == 'crash' else 'build4-short.bin')); up.send(a, img('build4-crash.bin' if sys.argv[1] == 'crash' else 'build4-short.bin'), lambda *_: 0)
    if sys.argv[1] == 'unconfirmed': r = until(lambda r: r['state'] == 'trial', 20); check('on trial', r.get('image') == want, r)
    else: time.sleep(4)
    r = until(lambda r: r['image'] == crc(three) and r['state'] == 'confirmed', 45); check('went back to the known-good version by itself', bool(r), r)
    log = open(os.environ['EMU_LOG'], errors='replace').read(); check('crash was real' if sys.argv[1] == 'crash' else 'no crash', ('[crash at' in log) == (sys.argv[1] == 'crash'))
sys.exit(bad > 0)
