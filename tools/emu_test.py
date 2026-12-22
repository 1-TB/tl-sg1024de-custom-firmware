"""Runs the real page handlers and the real updater CRC routine in a CPU emulator."""
import pathlib, struct, random
from unicorn import *
from unicorn.mips_const import *
R = pathlib.Path(__file__).resolve().parent.parent
stock, new = (R/'stock/stock.bin').read_bytes(), (R/'build/build1-dump.bin').read_bytes()
random.seed(1)
flash = bytearray(random.randbytes(0x200000))
STOP = 0x1F700000
phys = lambda a: a & 0x1FFFFFFF        # kseg0/1 -> physical; unicorn translates the same way

def machine(img):
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
    f = bytearray(flash); f[0x8000:0x8000+len(img)] = img; f[0x100000:0x100000+len(img)] = img
    mu.mem_map(phys(0xBF000000), 0x20000); mu.mem_map(phys(0xBFC00000), 0x100000)
    mu.mem_map(phys(0xB4000000), 0x200000); mu.mem_map(STOP, 0x1000)
    mu.mem_write(phys(0xBFC00000), bytes(f[:0x100000])); mu.mem_write(phys(0xB4000000), bytes(f))
    # same copies the startup code makes
    mu.mem_write(phys(0xBF000400), bytes(f[0x8720:0xAD14]))
    mu.mem_write(phys(0xBF0189D0), bytes(f[0xAD10:0xAD10+0x5560]))
    # function table installed at boot by 0xBFC37D48: vsprintf, memset, memcpy, next
    mu.mem_write(phys(0xBF00E87C), struct.pack('>4I', 0xBFC10FF8, 0xBF0196E4, 0xBF0196B8, 0xBF01970C))
    return mu, bytes(f)

def call(mu, fn, *args, hooks={}):
    def on(mu, a, size, _):
        for h, cb in hooks.items():
            if phys(a) == phys(h):
                mu.reg_write(UC_MIPS_REG_V0, cb(mu) or 0); mu.reg_write(UC_MIPS_REG_PC, mu.reg_read(UC_MIPS_REG_RA))
    if hooks: mu.hook_add(UC_HOOK_CODE, on)
    mu.reg_write(UC_MIPS_REG_SP, 0xBF01F000); mu.reg_write(UC_MIPS_REG_RA, 0xBF700000)
    for r, v in zip((UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2), args): mu.reg_write(r, v)
    mu.emu_start(fn, 0xBF700000, timeout=40_000_000)
    assert phys(mu.reg_read(UC_MIPS_REG_PC)) == STOP, hex(mu.reg_read(UC_MIPS_REG_PC))
    return mu.reg_read(UC_MIPS_REG_V0)

def page(img, fn):
    mu, f = machine(img); out = bytearray(); sizes = []
    def tcp(mu):
        p, n = mu.reg_read(UC_MIPS_REG_A1), mu.reg_read(UC_MIPS_REG_A2)
        sizes.append(n); out.extend(mu.mem_read(phys(p), n)); return 0
    call(mu, fn, 0xBF01E800, hooks={0xBFC38544: tcp})   # 0xBFC38544 = tcp write
    return bytes(out), f, max(sizes)

diff = [i for i in range(len(stock)) if stock[i] != new[i]]
assert all(i < 4 or 0x35444 <= i < 0x35504 for i in diff); print('changed bytes:', len(diff), 'outside CRC and the 2 handlers: 0')
mu, _ = machine(new)
assert call(mu, 0xBF01A928, 0, 0xB4100010, 0xF6FF0) == struct.unpack('>I', new[:4])[0]; print("switch's own CRC routine accepts the image")
for img, name in ((stock, 'stock'), (new, 'patched')):
    for fn, off, n in ((0xBFC3D4A4, 0, 0x8000), (0xBFC3D444, 0x1F0000, 0x10000)):
        body, f, mx = page(img, fn)
        head, _, rest = body.partition(b'\r\n\r\n')
        ok = rest == f[off:off+n]
        print(name, hex(fn), head[:15], 'body', len(rest), 'max tcp write', mx, 'is flash dump:', ok)
        assert ok == (name == 'patched')
print('PASS')
