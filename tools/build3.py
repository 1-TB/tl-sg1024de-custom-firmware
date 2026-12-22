"""Build 3: build 2 plus the signed JSON API (/api/v1/) and the web manager (/ui). The API key is baked in: build/build3.bin is a secret."""
import collections, gzip, hashlib, os, pathlib, secrets, struct, subprocess, sys, zlib
from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_BIG_ENDIAN
import build2
ROOT, BASE = build2.ROOT, build2.BASE
CODE, UI, END = 0xBFCDA100, 0xBFCE0000, 0xBFC08000 + 0xF7000
GATE_LUI, GATE_LOW = 0xBFC37E30, 0xBFC37E38      # lui/addiu a2: the request handler given to the web server

SAVE = 0xBFC4F1A8                                # sal_flash_cfg_save: writes the configuration to flash

def api_key():
    f = ROOT / 'api.key'
    if not f.exists():
        with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as h: h.write(secrets.token_hex(32) + '\n')
    k = bytes.fromhex(f.read_text().strip()); assert len(k) == 32
    return k

def compile_api(ui):
    b = ROOT / 'build'; cfg = b / 'api_config.h'; cfg.touch(mode=0o600); cfg.chmod(0o600)
    cfg.write_text(f'static const u8 API_KEY[32] = {{{",".join(map(str, api_key()))}}};\n#define UI_DATA {UI:#x}\n#define UI_SIZE {len(ui)}\n#define API_BUILD 3\n')
    zig = [sys.executable, '-m', 'ziglang']; o, elf = b / 'api.o', b / 'api.elf'
    subprocess.run(zig + ['cc', '-target', 'mips-freestanding-eabi', '-mcpu=mips32r2+soft_float+noabicalls', '-Os', '-ffreestanding', '-fno-builtin', '-fno-PIC', '-mno-abicalls', '-G0',
        '-fno-stack-protector', '-fno-sanitize=all', '-fomit-frame-pointer', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables', '-Wall', '-Wextra', '-Werror', '-c', str(ROOT / 'src/api.c'), '-o', str(o)], check=True)
    subprocess.run(zig + ['ld.lld', '-T', str(ROOT / 'src/api.ld'), str(o), '-o', str(elf)], check=True)
    e = elf.read_bytes(); shoff, = struct.unpack_from('>I', e, 32); n, stri = struct.unpack_from('>HH', e, 48)
    sh = [struct.unpack_from('>10I', e, shoff + 40 * i) for i in range(n)]
    sec = {e[sh[stri][4] + s[0]:].split(b'\0')[0]: s for s in sh}
    code, sym = sec[b'.code'], sec[b'.symtab']; assert code[3] == CODE == struct.unpack_from('>I', e, 24)[0]
    text = max(v - CODE + z for v, z, i in (struct.unpack_from('>IIB', e, x + 4) for x in range(sym[4], sym[4] + sym[5], 16)) if i & 15 == 2)     # end of last function
    strs = sh[sym[6]][4]; hook = [v for n, v in (struct.unpack_from('>II', e, x) for x in range(sym[4], sym[4] + sym[5], 16)) if e[strs + n:].split(b'\0')[0] == b'save_hook']
    return e[code[4]:code[4] + code[5]], text, hook[0]

def build(stock):
    d = bytearray(build2.build(stock)); two = bytes(d)
    ui = gzip.compress((ROOT / 'web/index.html').read_bytes(), 9, mtime=0); blob, text, hook = compile_api(ui)
    assert CODE + len(blob) <= UI and UI + len(ui) <= END, (len(blob), len(ui))
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_BIG_ENDIAN); md.skipdata = True
    known = {i.mnemonic for i in md.disasm(stock[0x2D10:0x4C000], BASE + 0x2D10)}; ours = list(md.disasm(blob[:text], CODE)); assert len(ours) == text // 4
    ours = [i for i in ours if i.bytes != b'\x04\x17\x00\x01']       # trap words the linker puts between functions, never reached
    known |= {'not', 'multu'}                                       # nor with $zero; plain MIPS32 multiply
    new = {i.mnemonic for i in ours} - known; assert not new, f'instructions stock never uses: {new}'
    assert not any('$gp' in i.op_str for i in ours), 'code uses $gp'
    allowed = [range(0, 4)]
    def put(a, data, old=None):
        o = a - BASE; assert d[o:o + len(data)] == (old or b'\xff' * len(data)), hex(a); d[o:o + len(data)] = data; allowed.append(range(o, o + len(data)))
    put(CODE, blob); put(UI, ui)
    put(GATE_LUI, struct.pack('>I', 0x3C060000 | (CODE + 0x8000) >> 16), bytes.fromhex('3c06bfc4')); put(GATE_LOW, struct.pack('>I', 0x24C60000 | CODE & 0xFFFF), bytes.fromhex('24c6c688'))
    put(SAVE, struct.pack('>II', 0x08000000 | (hook & 0x0FFFFFFF) >> 2, 0), bytes.fromhex('27bdffd8afbf0024'))     # j save_hook; nop
    struct.pack_into('>I', d, 0, zlib.crc32(d[build2.CRC_START:build2.CRC_END]))
    assert all(any(i in r for r in allowed) for i in range(len(d)) if d[i] != two[i]) and len(d) == len(two)
    print(f'api: code {text} + data {len(blob) - text} bytes; web manager {len(ui)} bytes compressed; {END - UI - len(ui)} bytes free'); return bytes(d)

if __name__ == '__main__':
    out = build((ROOT / 'stock/stock.bin').read_bytes()); f = ROOT / 'build/build3.bin'; f.touch(mode=0o600); f.chmod(0o600); f.write_bytes(out)
    print('build/build3.bin', len(out), hashlib.sha256(out).hexdigest())
