"""The patch in a release: our changes to TP-Link's image, without the API key and without TP-Link's code (that is copied from the user's own file).
Format: magic, SHA-256 of the stock image, SHA-256 of the result with key and CRC blanked, then operations: C to from length | D to length bytes."""
import hashlib, struct, zlib
MAGIC, KEY, CRC_END, MIN = b'TLSG1', 0xF6E00, 0xF7000, 24
sha = lambda b: hashlib.sha256(b).digest()
def blank(image): d = bytearray(image); d[0:4] = bytes(4); d[KEY:KEY + 32] = bytes(32); return bytes(d)
def make(stock, image):
    new = blank(image); assert len(stock) == len(new); ops, i, n = [], 0, len(new); lit = bytearray(); at = 0
    def flush():
        if lit: ops.append(struct.pack('>cII', b'D', at, len(lit)) + lit); lit.clear()
    while i < n:
        if new[i] == stock[i] and new[i:i + 8] == stock[i:i + 8]: flush(); i += 1; continue
        k = stock.find(new[i:i + MIN]) if i + MIN <= n else -1
        if k >= 0:
            size = MIN
            while i + size < n and k + size < n and new[i + size] == stock[k + size]: size += 1
            flush(); ops.append(struct.pack('>cIII', b'C', i, k, size)); i += size; continue
        if not lit: at = i
        lit.append(new[i]); i += 1
    flush(); return zlib.compress(MAGIC + sha(stock) + sha(new) + b''.join(ops), 9)
def stock_hash(patch): return zlib.decompress(patch)[5:37]
def apply(stock, patch, key):
    p = zlib.decompress(patch); assert p[:5] == MAGIC and len(key) == 32
    if sha(stock) != p[5:37]: raise ValueError('this is not the right TP-Link firmware file')
    d, i = bytearray(stock), 69; d[0:4] = bytes(4)
    while i < len(p):
        if p[i:i + 1] == b'C': to, src, size = struct.unpack_from('>III', p, i + 1); d[to:to + size] = stock[src:src + size]; i += 13
        else: to, size = struct.unpack_from('>II', p, i + 1); d[to:to + size] = p[i + 9:i + 9 + size]; i += 9 + size
    if len(d) != len(stock) or sha(d) != p[37:69]: raise ValueError('the patched image is wrong; download the installer again')
    d[KEY:KEY + 32] = key; struct.pack_into('>I', d, 0, zlib.crc32(d[16:CRC_END])); return bytes(d)
