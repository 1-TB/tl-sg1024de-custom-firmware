"""Explains the last crash the switch recorded. usage: crash.py   (SWITCH_URL or SWITCH_HOST picks the switch)"""
import os, pathlib, struct
from api import Api
CAUSES = {1: 'TLB modified', 2: 'read or fetch of unmapped memory', 3: 'write to unmapped memory', 4: 'unaligned read or fetch', 5: 'unaligned write', 6: 'bus error (instruction)', 7: 'bus error (data)', 8: 'syscall', 9: 'break', 10: 'unknown instruction', 12: 'overflow', 13: 'trap'}
REGS = 'at v0 v1 a0 a1 a2 a3 t0 t1 t9 s0 s1 s2 s3 sp ra'.split()
def explain(r):
    if not r['crash']: return f"no crash recorded; last API change step: {r['step']} (1 running, 2 applied, 3 answered)"
    w = struct.unpack(f">{len(r['crash']) // 8}I", bytes.fromhex(r['crash'])); code = w[2] >> 2 & 31
    return '\n'.join([f"{CAUSES.get(code, code)}, last call from {w[21]:08x}, interrupted code {w[1]:08x}, address {w[3]:08x}, cause {w[2]:08x}, status {w[4]:08x}, API step {r['step']}", ' '.join(f'{n}={v:08x}' for n, v in zip(REGS, w[6:22])),
        'code addresses on the stack: ' + ' '.join(f'{x:08x}' for x in w[23:] if 0xBFC08000 <= x < 0xBFD00000 or 0xBF0189D0 <= x < 0xBF01DF30)])
if __name__ == '__main__':
    root = pathlib.Path(__file__).resolve().parent.parent; env = root / '.env'; host = next((l.split('=', 1)[1].strip() for l in env.read_text().splitlines() if l.startswith('SWITCH_HOST=')), '') if env.exists() else ''
    print(explain(Api(os.environ.get('SWITCH_URL', f'http://{host}'), bytes.fromhex((root / 'api.key').read_text())).get('crash')))
