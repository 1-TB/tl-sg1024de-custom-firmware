"""Build 2 end to end: real HTTP parser, login check, dispatcher and table walk in the emulator. Only the raw table read and TCP write are mocked."""
import pathlib, random, re, struct, sys
from unicorn import *
from unicorn.mips_const import *
R = pathlib.Path(__file__).resolve().parent.parent
STOCK, NEW = (R/'stock/stock.bin').read_bytes(), (R/'build/build2.bin').read_bytes()
phys = lambda a: a & 0x1FFFFFFF
A = (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3)
SID = b'H_P_SSID=tplink_0123456789001122334455c00002c2dc610000'
random.seed(7)

def get(img, url, cookie=SID, table=None, real_read=False, count=False, fail_at=None):
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN); f = bytearray(b'\xff'*0x100000); f[0x8000:0x8000+len(img)] = img; f = f[:0x100000]
    for a, n in ((0xBF000000, 0x20000), (0xBFC00000, 0x100000), (0xBF700000, 0x1000), (0xBF800000, 0x4000), (0xBB000000, 0x10000)): mu.mem_map(phys(a), n)
    W = lambda a, x: mu.mem_write(phys(a), bytes(x)); w32 = lambda a, *v: W(a, struct.pack(f'>{len(v)}I', *(x & 0xFFFFFFFF for x in v)))
    W(0xBFC00000, f); W(0xBF000400, f[0x8720:0xAD14]); W(0xBF0189D0, f[0xAD10:0xAD10+0x5560]); w32(0xBF00E87C, 0xBFC10FF8, 0xBF0196E4, 0xBF0196B8, 0xBF01970C)
    CONN, ip = 0xBF01E000, bytes([10, 200, 10, 194])
    W(0xBF00F700+0x24, b'\x01'); w32(0xBF00F700+0x44, CONN); w32(CONN, 1); w32(CONN+0x2B0, -1); W(CONN+4+0x298, ip)
    w32(0xBF0110C4, 0xBFC3C688); w32(0xBF0109B8, -1); w32(0xBF0110D0, 1); W(0xBF018244, ip); W(0xBF001478, SID+b'\0')
    out, st = bytearray(), {'reads': 0, 'login': 0, 'minsp': 0xFFFFFFFF, 'ins': 0}
    r = lambda x: mu.reg_read(x) & 0xFFFFFFFF
    def ret(v=0): mu.reg_write(UC_MIPS_REG_V0, v); mu.reg_write(UC_MIPS_REG_PC, r(UC_MIPS_REG_RA))
    def tcp(*_): out.extend(mu.mem_read(phys(r(A[1])), r(A[2]))); ret()
    def login(*_): st['login'] += 1; ret()
    def raw(*_):            # hardware table read(unit, table, index, words)
        st['reads'] += 1; st['minsp'] = min(st['minsp'], r(UC_MIPS_REG_SP)); unit, tbl, i = r(A[0]), r(A[1]), r(A[2])
        assert unit == 0 and ((tbl == 10 and i < 0x2000) or (tbl == 4 and i < 0x40)), (unit, tbl, i)
        if fail_at is not None and st['reads'] > fail_at: return ret(0xF01C)
        slot = i + (0x2000 if tbl == 4 else 0); v = (table or {}).get(slot, 0)
        W(r(A[3]), v.to_bytes(12, 'big')); ret()
    def reg_w(*_): st['regs'] = st.get('regs', 0) + 1; ret()
    def reg_r(*_): st['regs'] = st.get('regs', 0) + 1; W(struct.unpack('>I', mu.mem_read(phys(r(UC_MIPS_REG_SP)+16), 4))[0], bytes(4)); ret()
    def pf(*_): st['printf'] = st.get('printf', 0) + 1; ret()
    hooks = [(0xBFC38544, tcp), (0xBFC386AC, lambda *_: ret()), (0xBFC3F510, login), (0xBFC11604, pf)] + ([(0xBFC1D980, reg_w), (0xBFC1D890, reg_r)] if real_read else [(0xBFC878BC, raw)])
    for a, h in hooks: mu.hook_add(UC_HOOK_CODE, h, begin=a, end=a); mu.hook_add(UC_HOOK_CODE, h, begin=phys(a), end=phys(a))
    if count: mu.hook_add(UC_HOOK_BLOCK, lambda m, a, size, u: st.__setitem__('ins', st['ins'] + size//4))
    q = b'GET '+url+b' HTTP/1.1\r\nHost: 192.0.2.27\r\nUser-Agent: Mozilla/5.0\r\nReferer: http://192.0.2.27/\r\nCookie: '+cookie+b'\r\n\r\n'
    W(0xBF800000, q); mu.reg_write(UC_MIPS_REG_SP, 0xBF01F800); mu.reg_write(UC_MIPS_REG_RA, 0xBF700000)
    for x, v in zip(A, (1, 0xBF800000, len(q))): mu.reg_write(x, v)
    saved = (UC_MIPS_REG_S0, UC_MIPS_REG_S3, UC_MIPS_REG_S7, UC_MIPS_REG_FP)
    for i, x in enumerate(saved): mu.reg_write(x, 0x1111*(i+1))
    mu.emu_start(0xBF01CBC8, 0xBF700000, timeout=60_000_000)
    assert phys(r(UC_MIPS_REG_PC)) == phys(0xBF700000), hex(r(UC_MIPS_REG_PC)); assert [r(x) for x in saved] == [0x1111*(i+1) for i in range(4)] and r(UC_MIPS_REG_SP) == 0xBF01F800
    return bytes(out), st

# field positions from the firmware's own descriptor 10 (0xBFC945D0): bit offset, width
def pack(mac, vid, port, age=2, static=0, hi=0, fid=1, ipmc=0): return ipmc << 86 | static << 83 | age << 81 | port << 76 | vid << 64 | hi << 60 | int.from_bytes(mac, 'big') << 12 | fid
def fake(n, cam=0):
    t = {}
    for i in random.sample(range(0x2000), n) + [0x2000+x for x in random.sample(range(0x40), cam)]:
        m = bytearray(random.randbytes(6)); m[0] &= 0xFE; t[i] = (bytes(m), random.randrange(1, 4095), random.randrange(28), random.randrange(1, 4), random.randrange(2), random.randrange(16), random.randrange(4096))
    return t
def line(i, e): m, vid, port, age, static, hi, fid = e; return f"{m.hex(':')} {vid:04d} {port:02d} {age} {static<<4|hi:02x} {i:04x} {fid:03x}".encode()
def rows(page): return re.findall(rb'^(?:[0-9a-f]{2}:){5}[0-9a-f]{2} .*$', page, re.M)
URL = b'/MacTableRpm.htm'
for n, cam, q in ((0, 0, b''), (60, 5, b''), (1024, 0, b''), (3000, 9, b''), (3000, 9, b'?p=0'), (3000, 9, b'?p=7'), (3000, 9, b'?p=8'), (60, 5, b'?p=9'), (60, 5, b'?x')):
    t = fake(n, cam); raw = {i: pack(*e) for i, e in t.items()}
    free = [i for i in range(0x2000) if i not in t]     # must be skipped: IP multicast, multicast MAC, aged-out leftovers
    for i, v in zip(random.sample(free, 3), (pack(b'\2'*6, 1, 1, ipmc=1), pack(b'\1\0\x5e\1\2\3', 1, 1), pack(b'\2'*6, 1, 1, age=0))): raw[i] = v
    page, st = get(NEW, URL+q, table=raw); lo, hi = 0, 0x2040
    if q[:3] == b'?p=' and q[3:] != b'9': lo = int(q[3:])*1024; hi = min(lo+1024, 0x2040)
    if q == b'?x': print('?x (malformed query):', 'rejected by the stock parser' if not page else 'answered', len(rows(page)), 'rows'); continue
    want = [line(i, t[i]) for i in sorted(t) if lo <= i < hi]; end = re.search(rb'end (\d{5}) ([0-9a-f]{4}) ([0-9a-f]{8})', page).groups()
    assert rows(page) == want[:1024] and int(end[0]) == len(want[:1024]) and end[2] == b'00000000' and page.startswith(b'HTTP/1.1 200') and page.endswith(b'</html>') and 'printf' not in st
    assert (int(end[1], 16) == hi) == (len(want) <= 1024) or len(want) == 1024
    print(f'{q.decode() or "all":4} {n}+{cam} entries: {len(want)} expected, page matches, {len(page)} bytes, end={[x.decode() for x in end]}, stack {0xBF01F800-st["minsp"]:#x}')
page, st = get(NEW, URL, table={}, fail_at=100); assert b'end 00000 0064 0000f01c' in page and st['reads'] == 101; print('hardware read error: stops at once and reports it')
page, st = get(NEW, URL, cookie=b'H_P_SSID=wrong', table={}); assert st['login'] == 1 and st['reads'] == 0; print('wrong cookie: login page, table not read')
for u in (b'/help/UserAccountHelpRpm.htm', b'/help.css'): assert get(NEW, u)[0] == get(STOCK, u)[0]; print(u.decode(), 'same as stock')
for q in (b'?p=0', b''):
    page, st = get(NEW, URL+q, real_read=True, count=True); print('real table_read,', q.decode() or 'all', ':', st, page[-52:-20]); assert 'printf' not in st
print('PASS')
