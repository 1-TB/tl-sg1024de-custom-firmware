"""Build 3 and up: build 2 plus the signed JSON API (/api/v1/), the web manager (/ui) and the update loader. usage: build3.py [number]
The API key is baked in: build/build*.bin are secrets."""
import collections, gzip, hashlib, os, pathlib, secrets, struct, subprocess, sys, zlib
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_BIG_ENDIAN
import build2
ROOT, BASE = build2.ROOT, build2.BASE
UI, UI_MAX = 0xBFCA9500, 0xCB00                  # the web manager takes the place of TP-Link's menu scripts, styles and first pages; only TP-Link's page code (0xBFC3FA00 on) reads them
CODE, END = 0xBFCDA100, 0xBFC08000 + 0xF7000
GATE_LUI, GATE_LOW = 0xBFC37E30, 0xBFC37E38      # lui/addiu a2: the request handler given to the web server

LOADER, STARTUP = 0xBFC08720, 0xBFC08410         # the loader takes the place of the start-up data, which moves to DATA
DATA, DATA_LEN, DATA_REFS = 0xBFCFC000, 0x25F0, (0xBFC0865C, 0xBFC08664)      # initial values of variables, copied to RAM once at startup (lui/addiu pairs: start, end)
KEY = 0xBFCFEE00                                 # API key: a block that updates never contain
VECTORS = 0xBFCE3C00
UI_END = 0xBFC08000 + 0xDC000                    # then the update area, 24 blocks that must stay blank
SAVE = 0xBFC4F1A8                                # sal_flash_cfg_save: writes the configuration to flash

def api_key():
    f = ROOT / 'api.key'
    if not f.exists():
        with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as h: h.write(secrets.token_hex(32) + '\n')
    k = bytes.fromhex(f.read_text().strip()); assert len(k) == 32
    return k

def compile_c(name, base):
    """src/<name>.c linked at base with src/<name>.ld: code bytes, length of the machine code in it, symbols"""
    b = ROOT / 'build'; zig = [sys.executable, '-m', 'ziglang']; o, elf = b / f'{name}.o', b / f'{name}.elf'
    subprocess.run(zig + ['cc', '-target', 'mips-freestanding-eabi', '-mcpu=mips32r2+soft_float+noabicalls', '-Os', '-ffreestanding', '-fno-builtin', '-fno-PIC', '-mno-abicalls', '-G0',
        '-fno-stack-protector', '-fno-sanitize=all', '-fomit-frame-pointer', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall', '-Wextra', '-Werror', '-c', str(ROOT / f'src/{name}.c'), '-o', str(o)], check=True)
    subprocess.run(zig + ['ld.lld', '-T', str(ROOT / f'src/{name}.ld'), str(o), '-o', str(elf)], check=True)
    e = elf.read_bytes(); shoff, = struct.unpack_from('>I', e, 32); n, stri = struct.unpack_from('>HH', e, 48)
    sh = [struct.unpack_from('>10I', e, shoff + 40 * i) for i in range(n)]
    sec = {e[sh[stri][4] + s[0]:].split(b'\0')[0]: s for s in sh}
    code, sym = sec[b'.code'], sec[b'.symtab']; assert code[3] == base == struct.unpack_from('>I', e, 24)[0]
    syms = [struct.unpack_from('>IIIB', e, x) for x in range(sym[4], sym[4] + sym[5], 16)]; strs = sh[sym[6]][4]
    text = max(v - base + z for _, v, z, i in syms if i & 15 == 2)     # end of last function
    return e[code[4]:code[4] + code[5]], text, {e[strs + n:].split(b'\0')[0].decode(): v for n, v, z, i in syms}

def words(*w): return struct.pack(f'>{len(w)}I', *w)
def hi_lo(a): return (a + 0x8000) >> 16, a & 0xFFFF
def loader_stub(size):                           # copies the loader to RAM, calls it, then starts the firmware
    src = LOADER + 15 * 4
    return words(0x3C08BFC0, 0x35080000 | src & 0xFFFF, 0x3C09BF01, 0x252A0000 | size, 0x8D0B0000, 0x25080004, 0xAD2B0000, 0x25290004, 0x152AFFFB, 0, 0x3C19BF01, 0x0320F809, 0, 0x08000000 | (STARTUP & 0x0FFFFFFF) >> 2) + bytes(4)
DONE = 0x4C4F4144                                # last word of the first block
# First code after the header. The bootloader copies byte by byte, front to back. If the last word is missing, the power was cut during that copy:
# make the header invalid with the bootloader's own write routine and restart, so it copies again. Only a cut within these first bytes stays fatal.
ENTRY = words(0x3C08B401, 0x8D088FFC, 0x3C090000 | DONE >> 16, 0x35290000 | DONE & 0xFFFF, 0x15090003, 0, 0x08000000 | (LOADER & 0x0FFFFFFF) >> 2, 0,
    0x27BDFFE0, 0xAFA00010, 0x27A40010, 0x3C05B400, 0x34A58004, 0x3C19BF00, 0x37392738, 0x0320F809, 0x24060004, 0x3C08BB00, 0x3409FFFF, 0xAD09003C, 0x1000FFFF, 0)
def vectors(old, crash):                         # exception vectors: startup copies this 1 KB to the start of RAM
    to = lambda: words(0x3C1B0000 | (crash + 0x8000) >> 16, 0x277B0000 | crash & 0xFFFF, 0x03600008, 0)                      # lui/addiu k1; jr k1; nop
    v = bytearray(old); v[0:16] = to(); v[0x100:0x110] = to()                                                                 # TLB refill, cache error
    v[0x180:0x1C0] = words(0x401A6800, 0x335A007C, 0x17400005, 0x3C1BBF02, 0x277B89D0, 0x03600008, 0, 0) + to() + bytes(16)     # interrupts go to the stock handler, the rest is a crash
    return bytes(v)

def build(stock, number=3, extra=''):
    (ROOT / 'build').mkdir(mode=0o700, exist_ok=True)
    d = bytearray(build2.build(stock)); two = bytes(d)
    page = (ROOT / 'web/index.html').read_text() if 'STOCK_PAGES' not in extra else '<!doctype html><title>Test image with the stock pages</title>'; ui = gzip.compress(''.join(l.strip() + '\n' for l in page.splitlines() if l.strip() and not l.startswith('// ')).encode(), 9, mtime=0)
    (ROOT / 'build/api_config.h').write_text(f'#define UI_DATA {UI:#x}\n#define UI_SIZE {len(ui)}\n#define API_BUILD {number}\n{extra}')
    blob, text, sym = compile_c('api', CODE)
    ldr, ltext, _ = compile_c('loader', 0xBF010000); ldr += bytes(-len(ldr) % 4)
    print(f'API {len(blob)} of {VECTORS - CODE} bytes, web manager {len(ui)} of {UI_MAX}')
    assert CODE + len(blob) <= VECTORS and len(ui) <= UI_MAX
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN); md.skipdata = True
    known = {i.mnemonic for i in md.disasm(stock[0x2D10:0x4C000], BASE + 0x2D10)}; ours = list(md.disasm(blob[:text], CODE)) + list(md.disasm(ldr[:ltext], 0xBF010000)); assert len(ours) == (text + ltext) // 4
    ours = [i for i in ours if i.bytes != b'\x04\x17\x00\x01']       # trap words the linker puts between functions, never reached
    known |= {'not', 'multu'} | ({'break'} if 'TEST_CRASH' in extra else set())                                       # nor with $zero; plain MIPS32 multiply
    new = {i.mnemonic for i in ours} - known; assert not new, f'instructions stock never uses: {new}'
    assert not any('$gp' in i.op_str for i in ours), 'code uses $gp'
    allowed = [range(0, 4)]
    def put(a, data, old=None):
        o = a - BASE; assert d[o:o + len(data)] == (old or b'\xff' * len(data)), hex(a); d[o:o + len(data)] = data; allowed.append(range(o, o + len(data)))
    put(CODE, blob); put(UI, ui, bytes(d[UI - BASE:UI - BASE + len(ui)]))
    put(0xBFC458D4, words(0x2402FFFF), words(0x0C000000 | (0xBFC38260 & 0x0FFFFFFF) >> 2))      # Easy Smart protocol (UDP 29808): its start gets -1 instead of a socket
    if 'STOCK_PAGES' not in extra:               # the server's own parameter list has 80 entries and no limit; nothing here reads it, so both parsers stay at entry 0
        for a in (0xBFC0EA34, 0xBFC0EE80): put(a, words(0x24420000), words(0x24420001))
    put(GATE_LUI, struct.pack('>I', 0x3C060000 | (CODE + 0x8000) >> 16), bytes.fromhex('3c06bfc4')); put(GATE_LOW, struct.pack('>I', 0x24C60000 | CODE & 0xFFFF), bytes.fromhex('24c6c688'))
    put(SAVE, struct.pack('>II', 0x08000000 | (sym['save_hook'] & 0x0FFFFFFF) >> 2, 0), bytes.fromhex('27bdffd8afbf0024'))     # j save_hook; nop
    put(0xBFC37B54, words(0x0C000000 | (sym['trial_tick'] & 0x0FFFFFFF) >> 2), words(0x0C000000 | (0xBFC3E580 & 0x0FFFFFFF) >> 2))
    put(0xBFC0ECA4, words(0x0C000000 | (sym['compare_upload'] & 0x0FFFFFFF) >> 2), words(0x0C000000 | (0xBFC33C70 & 0x0FFFFFFF) >> 2))
    put(0xBFC0EDA0, words(0x0C000000 | (sym['compare_type'] & 0x0FFFFFFF) >> 2), words(0x0C000000 | (0xBFC33C70 & 0x0FFFFFFF) >> 2))
    put(KEY, api_key())
    # the start-up data moves to the end, the loader takes its place; TP-Link's bootloader copies only this first block
    at = LOADER - BASE; data = bytes(d[at:at + DATA_LEN]); put(DATA, data); stub = loader_stub(len(ldr)); assert len(stub) == 60
    new = stub + ldr; assert at + len(new) <= 0x1000, len(ldr)
    put(LOADER, new.ljust(DATA_LEN, b'\xff'), data); assert at + len(new) <= 0xFFC
    put(VECTORS, vectors(bytes(d[0x10:0x410]), sym['crash_entry']))
    for ref, old, to in ((DATA_REFS[0], 0xBFC08720, DATA), (DATA_REFS[1], 0xBFC08720 + DATA_LEN, DATA + DATA_LEN), (0xBFC08628, 0xBFC08010, VECTORS), (0xBFC08630, 0xBFC08410, VECTORS + 0x400)):
        (h0, l0), (h1, l1) = hi_lo(old), hi_lo(to); lui, add = struct.unpack_from('>2I', d, ref - BASE); assert lui & 0xFFFF == h0 and add & 0xFFFF == l0
        put(ref, words(lui & 0xFFFF0000 | h1, add & 0xFFFF0000 | l1), words(lui, add))
    put(BASE + 0x10, ENTRY, bytes(d[0x10:0x10 + len(ENTRY)])); put(BASE + 0xFFC, words(DONE)); assert len(ENTRY) <= 0x180     # start; replaces unused exception entries
    put(BASE + 4, words(0xFF0), bytes(d[4:8]))
    assert set(d[UI_END - BASE:DATA - BASE]) == {0xFF}, 'the update area must be blank'
    struct.pack_into('>I', d, 0, zlib.crc32(d[build2.CRC_START:build2.CRC_END]))
    assert all(any(i in r for r in allowed) for i in range(len(d)) if d[i] != two[i]) and len(d) == len(two)
    print(f'api: code {text} + data {len(blob) - text} bytes; loader {len(new)} of {0x1000 - at} bytes'); return bytes(d)

if __name__ == '__main__':
    num = int(sys.argv[1]) if len(sys.argv) > 1 else 3; test = {'crash': '#define TEST_CRASH\n', 'short': '#define TRIAL_SECONDS 12\n', 'stock': '#define STOCK_PAGES\n', '': ''}; kind = (sys.argv + ['', ''])[2] if len(sys.argv) > 2 else ''     # test images for the emulator
    out = build((ROOT / 'stock/stock.bin').read_bytes(), num, test[kind]); f = ROOT / f'build/build{num}{kind and "-" + kind}.bin'; f.touch(mode=0o600); f.chmod(0o600); f.write_bytes(out)
    print(f.relative_to(ROOT), len(out), hashlib.sha256(out).hexdigest())
