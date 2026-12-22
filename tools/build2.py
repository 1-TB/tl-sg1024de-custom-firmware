"""Build 2: MAC table page at /MacTableRpm.htm, TDDP (UDP 1040) not started. Built from stock, so no flash-dump pages."""
import collections, hashlib, pathlib, struct, subprocess, sys, zlib
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_BIG_ENDIAN
ROOT = pathlib.Path(__file__).resolve().parent.parent
SHA = 'd2e5b1b6802b2e8a644b8663e2fa917423961ada6239cdd829f86399b8889a23'
BASE, CODE, CODE_MAX = 0xBFC08000, 0xBFCD9100, 0x1000
CRC_START, CRC_END = 0x10, 0x10 + 0xF6FF0
OLD_URL, NEW_URL = b'/help/IpSettingHelpRpm.htm\0', b'/MacTableRpm.htm\0'
HANDLER = 0xBFC3D4A4         # handler of OLD_URL, reached only through the login check
TDDP_CALL = 0xBFC2E86C       # jal tddp_init in the startup task

def compile_page():
    zig = [sys.executable, '-m', 'ziglang']
    o, elf, out = (ROOT / 'build' / n for n in ('mactable.o', 'mactable.elf', 'mactable.bin'))
    subprocess.run(zig + ['cc', '-target', 'mips-freestanding-eabi', '-mcpu=mips32r2+soft_float+noabicalls', '-Os', '-ffreestanding', '-fno-builtin', '-fno-PIC',
        '-mno-abicalls', '-G0', '-fno-stack-protector', '-fno-sanitize=all', '-fomit-frame-pointer', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
        '-Wall', '-Wextra', '-Werror', '-c', str(ROOT / 'src/mactable.c'), '-o', str(o)], check=True)
    subprocess.run(zig + ['ld.lld', '-T', str(ROOT / 'src/link.ld'), str(o), '-o', str(elf)], check=True)
    e = elf.read_bytes(); shoff, = struct.unpack_from('>I', e, 32); n, stri = struct.unpack_from('>HH', e, 48)
    sh = [struct.unpack_from('>10I', e, shoff + 40 * i) for i in range(n)]
    name = lambda s: e[sh[stri][4] + s[0]:].split(b'\0')[0]
    sec = {name(s): s for s in sh}
    code = sec[b'.code']; assert code[3] == CODE and struct.unpack_from('>I', e, 24)[0] == CODE
    sym = sec[b'.symtab']; strs = sh[sym[6]]; size = None
    for off in range(sym[4], sym[4] + sym[5], 16):
        nm, val, sz, *_ = struct.unpack_from('>IIIBBH', e, off)
        if e[strs[4] + nm:].split(b'\0')[0] == b'mac_table_page': size = sz; assert val == CODE
    blob = e[code[4]:code[4] + code[5]]; out.write_bytes(blob)
    return blob, size

def build(stock):
    assert hashlib.sha256(stock).hexdigest() == SHA, 'not the expected stock image'
    d = bytearray(stock); assert zlib.crc32(d[CRC_START:CRC_END]) == struct.unpack_from('>I', d, 0)[0]
    rd = lambda a: struct.unpack_from('>I', d, a - BASE)[0]
    wr = lambda a, v: struct.pack_into('>I', d, a - BASE, v)
    blob, text = compile_page(); assert len(blob) <= CODE_MAX
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN); md.skipdata = True
    known = {i.mnemonic for i in md.disasm(bytes(d[0x2D10:0x4C000]), BASE + 0x2D10)}
    ours = list(md.disasm(blob[:text], CODE)); assert len(ours) == text // 4
    new = {i.mnemonic for i in ours} - known; assert not new, f'instructions stock never uses: {new}'
    assert not any('$gp' in i.op_str for i in ours), 'code uses $gp'
    at = CODE - BASE; assert set(d[at:at + CODE_MAX]) == {0xFF}, 'target area is not free'
    d[at:at + len(blob)] = blob
    assert rd(HANDLER) == 0x27BDFFE8
    wr(HANDLER, 0x08000000 | (CODE & 0x0FFFFFFF) >> 2); wr(HANDLER + 4, 0)     # j mac_table_page; nop
    assert d.count(OLD_URL) == 1; i = d.find(OLD_URL); d[i:i + len(OLD_URL)] = NEW_URL.ljust(len(OLD_URL), b'\0')
    assert rd(TDDP_CALL) == 0x0C000000 | (0xBFC4AB2C & 0x0FFFFFFF) >> 2 and rd(TDDP_CALL + 4) == 0
    wr(TDDP_CALL, 0)
    struct.pack_into('>I', d, 0, zlib.crc32(d[CRC_START:CRC_END]))
    diff = [i for i in range(len(d)) if d[i] != stock[i]]; allowed = [range(0, 4), range(HANDLER - BASE, HANDLER - BASE + 8), range(i, i + len(OLD_URL)), range(TDDP_CALL - BASE, TDDP_CALL - BASE + 4), range(at, at + len(blob))]
    url = stock.find(OLD_URL); allowed[2] = range(url, url + len(OLD_URL))
    assert all(any(x in r for r in allowed) for x in diff) and len(d) == len(stock)
    print(f'code {text} bytes + data {len(blob) - text}, {len(diff)} bytes differ from stock, instructions: {dict(collections.Counter(i.mnemonic for i in ours))}')
    return bytes(d)

if __name__ == '__main__':
    out = build((ROOT / 'stock/stock.bin').read_bytes()); (ROOT / 'build/build2.bin').write_bytes(out)
    print('build/build2.bin', len(out), hashlib.sha256(out).hexdigest())
