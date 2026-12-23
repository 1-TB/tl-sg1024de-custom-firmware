"""Build 1: two login-protected help pages return raw flash. No other behaviour changes."""
import hashlib, pathlib, struct, zlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHA = 'd2e5b1b6802b2e8a644b8663e2fa917423961ada6239cdd829f86399b8889a23'
BASE = 0xBFC08000            # address of file offset 0
CRC_START, CRC_END = 0x10, 0x10 + 0xF6FF0
SEND = 0xBF01BF68            # http_send(conn, ptr, len)
# handler -> (flash address, instruction that sets $a2 = length)
PAGES = {
    0xBFC3D4A4: (0xB4000000, 0x34068000),  # IpSettingHelp   -> bootloader, 0x8000 bytes
    0xBFC3D444: (0xB41F0000, 0x3C060001),  # UserAccountHelp -> signature + settings, 0x10000 bytes
}

def build(stock: bytes) -> bytes:
    assert hashlib.sha256(stock).hexdigest() == SHA, 'not the expected stock image'
    d = bytearray(stock)
    assert zlib.crc32(d[CRC_START:CRC_END]) == struct.unpack_from('>I', d, 0)[0]
    rd = lambda a: struct.unpack_from('>I', d, a - BASE)[0]
    wr = lambda a, v: struct.pack_into('>I', d, a - BASE, v)
    for fn, (ptr, set_len) in PAGES.items():
        assert rd(fn + 0x30) >> 16 == 0x3C05            # lui   $a1, hi
        assert rd(fn + 0x38) >> 16 == 0x24A5            # addiu $a1, $a1, lo
        assert rd(fn + 0x3C) == 0x0C000000 | (SEND & 0x0FFFFFFF) >> 2
        assert rd(fn + 0x40) >> 16 == 0x2406            # addiu $a2, $zero, len
        assert ptr & 0x8000 == 0
        wr(fn + 0x30, 0x3C050000 | ptr >> 16)
        wr(fn + 0x38, 0x24A50000 | ptr & 0xFFFF)
        wr(fn + 0x40, set_len)
    struct.pack_into('>I', d, 0, zlib.crc32(d[CRC_START:CRC_END]))
    return bytes(d)

if __name__ == '__main__':
    (ROOT / 'build').mkdir(mode=0o700, exist_ok=True); out = build((ROOT / 'stock/stock.bin').read_bytes())
    (ROOT / 'build/build1-dump.bin').write_bytes(out)
    print('build/build1-dump.bin', len(out), hashlib.sha256(out).hexdigest())
