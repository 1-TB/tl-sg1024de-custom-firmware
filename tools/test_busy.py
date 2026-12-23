"""Timers while the switch is busy: a port restart of 5 s and an undo timer of 12 s, with constant reads of the address table. Needs the slow emulator:
(cd emu && cargo build --release --features slow --target-dir target-slow); EMU_BIN=emu/target-slow/release/emu tools/emu.sh IMAGE; SWITCH_URL=http://127.0.0.1:PORT test_busy.py
BUSY=0: without the reads, for STOP_TIMER1=1 (hardware timer 1 stands still)."""
import os, pathlib, sys, threading, time
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
key = bytes.fromhex((ROOT / 'api.key').read_text()); a, b = Api(B, key), Api(B, key); stop = False; bad = 0; pages = []
def check(name, ok, info): global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, info, flush=True)
def load():
    p = 0
    while not stop:
        t = time.time()
        try: b.get(f'macs?p={p % 8}'); pages.append(time.time() - t); p += 1
        except Exception: time.sleep(.3)
def timed(f):
    t = time.time(); r = f(); return time.time() - t, r
print('seconds per request:', {p: round(min(timed(lambda: a.get(p))[0] for _ in range(3)), 2) for p in ('system', 'vlans', 'ports', 'features', 'macs?p=0')}, flush=True)
if os.environ.get('BUSY') != '0': threading.Thread(target=load, daemon=True).start(); time.sleep(1)
t = time.time(); r = a.post('port/cycle', port=3, seconds=5); assert r.get('ok'), r
while time.time() - t < 28 and a.get('ports')['cycling']: time.sleep(.1)
d = time.time() - t; check('port restart of 5 s', 4.5 < d < 8.5, f'took {d:.1f} s; {len(pages)} pages, {sum(pages) / max(1, len(pages)):.2f} s each')
nonce = a.raw('/api/v1/hello')['nonce']; t = time.time(); r = a.post('led', on=0, undo=12); assert r.get('ok'), r
last = t                                # last answer before the restart; a request sent while it restarts just hangs
while time.time() - t < 24:
    try:
        if a.raw('/api/v1/hello')['nonce'] != nonce: break
        last = time.time()
    except Exception: break
    time.sleep(.2)
d = last - t; check('undo timer of 12 s', 11 < d < 16, f'ended after {d:.1f} s'); stop = True; sys.exit(bad > 0)
