"""Port cycle against a running emulator. usage: SWITCH_URL=http://127.0.0.1:PORT EMU_LOG=... test_cycle.py"""
import os, pathlib, re, sys, time
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
a = Api(B, bytes.fromhex((ROOT / 'api.key').read_text())); bad = 0
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info, flush=True)
def port(n): r = a.get('ports'); return r['ports'][n - 1] | {'cycling': r['cycling'], 'undoIn': r['undoIn']}
def wait_up(n, limit):
    t = time.time()
    while time.time() - t < limit:
        if port(n)['link']: return time.time() - t
        time.sleep(0.2)
def settings(): return a.get('vlans'), a.get('features'), [(p['enabled'], p['speedSetting'], p['flowControl'], p['pvid']) for p in a.get('ports')['ports']]
def flash_ops(): return [int(x) for x in re.findall(r'\[reset \d+ at \d+ ms, (\d+) flash operations\]', open(os.environ['EMU_LOG'], errors='replace').read())]
before = settings(); check('port 3 starts linked', port(3)['link'] == 1)
for what, kw in (('no port', {}), ('port 0', {'port': 0}), ('port 25', {'port': 25}), ('0 seconds', {'port': 3, 'seconds': 0}), ('61 seconds', {'port': 3, 'seconds': 61}), ('text', {'port': 3, 'seconds': 'x'})):
    r = a.post('port/cycle', **kw); check('refused: ' + what, 'error' in r and port(3)['link'] == 1 and not port(3)['cycling'], r)
r = a.post('port/cycle', port=3, seconds=3); p = port(3); check('port is off, setting stays on, no undo timer', r == {'ok': 1, 'undoIn': 0} and p['link'] == 0 and p['enabled'] == 1 and p['cycling'] == 3 and p['undoIn'] == 0, (r, p))
check('other ports keep their link', port(1)['link'] == 1 and port(4)['link'] == 1)
r = a.post('port/cycle', port=4); check('second port has to wait', 'error' in r and port(4)['link'] == 1, r)
t = wait_up(3, 12); check('port comes back by itself', t is not None and not port(3)['cycling'], t); check('settings unchanged', settings() == before)
r = a.post('port/cycle', port=4, seconds=2); a.post('port', port=4, enabled=0); time.sleep(5); p = port(4); check('a port turned off meanwhile stays off', p['link'] == 0 and p['enabled'] == 0 and not p['cycling'], p)
r = a.post('port/cycle', port=4); check('refused: port that is off', 'error' in r, r); a.post('port', port=4, enabled=1); check('it can be turned on again', wait_up(4, 5) is not None)
# saving during a cycle must store the port as on; a restart ends the cycle
a.post('port/cycle', port=7, seconds=60); r = a.post('save'); check('saving during a cycle works', r.get('ok') == 1, r); old = a.raw('/api/v1/hello')['nonce']; a.post('restart'); end = time.time() + 25; back = False
while time.time() < end and not back:
    try: back = a.raw('/api/v1/hello')['nonce'] != old
    except OSError: pass
    time.sleep(0.4)
a.nonce = None; wait_up(7, 5); p = port(7); check('after a restart the port is on', back and p['link'] == 1 and p['enabled'] == 1 and not p['cycling'], p); check('settings survived', settings() == before)
a.post('port/cycle', port=1, seconds=1); check('works after a restart too', port(1)['link'] == 0 and wait_up(1, 8) is not None)
sys.exit(bad > 0)
