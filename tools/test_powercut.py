"""Cuts the power at every flash operation of an install, an update and a rollback, in the emulator with the real bootloader. No network.
usage: test_powercut.py [step]   step 1 = every operation (minutes), default 23; the dangerous spots are always covered completely"""
import concurrent.futures as cf, threading, os, pathlib, re, subprocess, sys, tempfile
import make_update as mu
ROOT = pathlib.Path(__file__).resolve().parent.parent; EMU = ROOT / 'emu/target/release/emu'; step = int(sys.argv[1]) if len(sys.argv) > 1 else 23
rd = lambda n: (ROOT / 'build' / n).read_bytes(); two, old, new = rd('build2.bin'), rd('build3.bin'), rd('build4.bin'); os.umask(0o077); T = tempfile.TemporaryDirectory(); D = pathlib.Path(T.name)
def flash(run, spare, state=None):
    f = bytearray((ROOT / 'build/emu/flash.bin').read_bytes()); f[0x8000:0x1F8000] = b'\xff' * 0x1F0000
    f[0x8000:0x8000 + len(run)] = run; f[0x100000:0x100000 + len(spare)] = spare
    if state is not None: f[0x8009] = state
    return f
def go(img, cut=0, tear=False, boots=1):
    p = D / f'{os.urandom(6).hex()}.bin'; p.write_bytes(img); log = ''
    for i in range(boots):
        r = subprocess.run([EMU, '--flash', p, '--save-flash', p, '--minsn', '2500', '--until', 'bfc2e9a4'] + (['--cut', str(cut)] if cut and not i else []) + (['--tear'] if tear else []), capture_output=True, text=True, errors='replace'); log += r.stderr
        if 'reached' not in r.stderr: break
    out = p.read_bytes(); p.unlink(); return 'reached' in r.stderr, out, log
def which(f):
    b = f[0x8010:0xFF000]; s = f[0x8009]
    return ('new' if b == new[16:0xF7000] else 'old' if b[:mu.STASH - 16] == old[16:mu.STASH] and b[mu.MANIFEST + 4096 - 16:] == old[mu.MANIFEST + 4096:0xF7000] else 'MIXED') + (' not installed' if s & 1 else '')
ops = lambda log: sum(map(int, re.search(r'flash: (\d+) erases, (\d+) programs', log).groups()))
slots = mu.make(new, mu.crc_list(old)); upd = flash(old, old, 0xFF & ~1 & ~16)
for s, d in slots.items(): a = 0x8000 + mu.STASH + 4096 * s; upd[a:a + 4096] = d
print(f'update: {len(slots)} slots')
gone = bytearray(two); gone[:16] = bytes(16)
trial = go(upd)[1]; assert which(trial) == 'new' and trial[0x8009] == 0xF8, (which(trial), hex(trial[0x8009]))
damaged = bytearray(upd); damaged[0x8000 + mu.STASH + 100] ^= 4
nospare = bytearray(upd); nospare[0x100500] ^= 4
bad = 0
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info, flush=True)
ok, f, log = go(damaged); check('damaged update is refused, old version runs', ok and which(f) == 'old' and not f[0x8009] & 32, which(f))
ok, f, log = go(nospare); check('no update without a known-good version', ok and which(f) == 'old' and not f[0x8009] & 32, which(f))
kept = bytearray(trial); kept[0x8009] &= ~8; ok, f, log = go(kept, boots=2); check('confirmed version stays', ok and which(f) == 'new' and ops(log) == 0, which(f))
# Record every flash operation once, rebuild the flash as it was at each cut, and start the switch from there.
# Safe means: a complete image starts, or the intact loader is about to install from the intact spare slot, which the uninterrupted run proves to work.
def boot(img):
    p = D / f'{os.urandom(6).hex()}.bin'; p.write_bytes(img)
    r = subprocess.run([EMU, '--flash', p, '--save-flash', p, '--minsn', '900', '--until', 'bf010000'], capture_output=True, text=True, errors='replace'); f = p.read_bytes()
    if 'reached' not in r.stderr: p.unlink(); return 'DEAD'
    if f[0x8009] & 1: p.unlink(); return 'installs again' if f[0x8010:0x9000] == f[0x100010:0x101000] and f[0x100010:0x1F7000] == old[16:0xF7000] else 'DAMAGED'
    r = subprocess.run([EMU, '--flash', p, '--save-flash', p, '--minsn', '2500', '--until', 'bfc2e9a4'], capture_output=True, text=True, errors='replace'); f = p.read_bytes(); p.unlink()
    return which(f) if 'reached' in r.stderr else 'DEAD'
def record(img):
    p, l = D / 'rec.bin', D / 'rec.log'; p.write_bytes(img)
    r = subprocess.run([EMU, '--flash', p, '--save-flash', p, '--log-ops', l, '--minsn', '4000', '--until', 'bfc2e9a4'], capture_output=True, text=True, errors='replace'); v = l.read_bytes(); out, i = [], 0
    while i < len(v): n = int.from_bytes(v[i + 1:i + 3], 'big'); out.append((v[i], int.from_bytes(v[i + 3:i + 7], 'big'), v[i + 7:i + 7 + n])); i += 7 + n
    return p.read_bytes(), 'reached' in r.stderr, out
def do(f, op, torn=False):
    o, a, d = op
    if o == 0x20: n = 2048 if torn else 4096; f[a:a + n] = b'\xff' * n
    else:
        for i, b in enumerate(d): f[a + i] &= b | (0x5A if torn else 0)           # torn: some of the bits are not written yet
cases = {'first install through the spare slot': (flash(gone, old), 'old'), 'update': (upd, 'new'), 'rollback of an unconfirmed version': (trial, 'old')}
def cut_points(img, log):
    """every operation in the first block and around each erase, the rest thinned out"""
    big = 9973 // max(1, 97 // step); return [n for n, (o, a, d) in enumerate(log) if (0x8000 <= a < 0x8100) or (0x8100 <= a < 0x9000 and n % step == 0) or (o == 0x20 and (a < 0xA000 or n % 7 == 0)) or n % big == 0 or len(log) - n < 12]
WORKERS = min(10, max(2, (os.cpu_count() or 4) - 4)); room = threading.Semaphore(2 * WORKERS)      # each waiting job holds a 2 MB flash image
def verify(case):
    name, (img, want) = case; f, ok, log = record(img); out = [(f'{name}: {len(log)} flash operations', ok and which(f) == want, which(f))]
    f, at, jobs, ends, dead = bytearray(img), 0, {}, {}, []
    for n in cut_points(img, log):
        while at < n: do(f, log[at]); at += 1
        for torn in (False, True):
            g = bytearray(f); torn and do(g, log[n], True); room.acquire(); j = ex.submit(boot, bytes(g)); j.add_done_callback(lambda _: room.release()); jobs[j] = (n, torn)
    for j in cf.as_completed(jobs):
        w = j.result(); ends[w] = ends.get(w, 0) + 1
        if w not in ('old', 'new', 'installs again'): dead.append((log[jobs[j][0]][1], w))
    risky = sorted({a - 0x8000 for a, _ in dead}); return out + [(f'{name}: {len(jobs)} power cuts {ends}, fatal at {len(risky)} bytes {risky[:1] + risky[-1:]}', all(6 <= a < 0x68 for a in risky) and (want != 'new' or not risky), risky[:50])]
with cf.ThreadPoolExecutor(WORKERS) as ex:
    only = os.environ.get('CASE')
    for c in cases.items():
        if only and not c[0].startswith(only): continue
        for x in verify(c): check(*x)
sys.exit(bad > 0)
