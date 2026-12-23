"""Packs the installer for a GitHub release: dist/tl-sg1024de-installer.pyz and its checksum. Contains no key and no TP-Link code. usage: make_release.py BUILD"""
import hashlib, io, pathlib, sys, zipfile
import build3, patchfile
ROOT = build3.ROOT; num = int(sys.argv[1]); stock = (ROOT / 'stock/stock.bin').read_bytes(); key = build3.api_key(); image = build3.build(stock, num); patch = patchfile.make(stock, image)
assert patchfile.apply(stock, patch, key) == image, 'patch and normal build differ'
raw = patchfile.zlib.decompress(patch); assert key not in raw and key.hex().encode() not in raw, 'the key is in the patch'
lit, i = [], 69
while i < len(raw):
    if raw[i:i + 1] == b'C': i += 13
    else: n = int.from_bytes(raw[i + 5:i + 9], 'big'); lit.append(raw[i + 9:i + 9 + n]); i += 9 + n
shared = max((sum(b[k:k + 24] in stock for k in range(0, len(b) - 24)) for b in lit), default=0); assert not shared, f'{shared} pieces of the stock image in the patch'
files = {'__main__.py': (ROOT / 'tools/installer.py').read_bytes(), 'patch.bin': patch, 'build.txt': str(num).encode(), 'LICENSE': (ROOT / 'LICENSE').read_bytes()} | {f: (ROOT / 'tools' / f).read_bytes() for f in ('api.py', 'make_update.py', 'patchfile.py', 'update.py')}
b = io.BytesIO()
with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
    for n, d in files.items(): z.writestr(zipfile.ZipInfo(n, (2026, 1, 1, 0, 0, 0)), d, zipfile.ZIP_DEFLATED)
out = b'#!/usr/bin/env python3\n' + b.getvalue(); assert key not in out; D = ROOT / 'dist'; D.mkdir(exist_ok=True); f = D / 'tl-sg1024de-installer.pyz'; f.write_bytes(out); h = hashlib.sha256(out).hexdigest()
(D / 'SHA256SUMS').write_text(f'{h}  {f.name}\n'); (ROOT / f'build/build{num}.bin').write_bytes(image); (ROOT / f'build/build{num}.bin').chmod(0o600)
print(f'{f.relative_to(ROOT)}: {len(out)} bytes, {sum(map(len, lit))} bytes of our own changes; sha256 {h}')
