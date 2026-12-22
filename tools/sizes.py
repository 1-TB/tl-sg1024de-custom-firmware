"""Size of every function in build/api.elf, largest first. usage: sizes.py [count]"""
import pathlib, struct, sys
e = (pathlib.Path(__file__).resolve().parent.parent / 'build/api.elf').read_bytes(); shoff, = struct.unpack_from('>I', e, 32); n, = struct.unpack_from('>H', e, 48)
sh = [struct.unpack_from('>10I', e, shoff + 40 * i) for i in range(n)]; st = next(s for s in sh if s[1] == 2); names = sh[st[6]][4]; out = []
for x in range(st[4], st[4] + st[5], 16):
    a, v, z, i = struct.unpack_from('>IIIB', e, x)
    if i & 15 == 2: out.append((z, e[names + a:].split(b'\0')[0].decode()))
print(sum(z for z, _ in out), 'bytes of code:', ', '.join(f'{n} {z}' for z, n in sorted(out, reverse=True)[:int(sys.argv[1]) if len(sys.argv) > 1 else 30]))
