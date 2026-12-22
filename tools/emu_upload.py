"""Replays a full HTTP firmware upload through the stock firmware's own receive, login and upgrade code."""
import pathlib, struct, sys, time
from unicorn import *
from unicorn.mips_const import *
R = pathlib.Path(__file__).resolve().parent.parent
stock, new = (R/'stock/stock.bin').read_bytes(), (R/(sys.argv[1] if len(sys.argv)>1 else 'build/build1-dump.bin')).read_bytes()
phys = lambda a: a & 0x1FFFFFFF
A = (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2)

def run(cookie_hdr=b'H_P_SSID=tplink_TESTCOOKIE', stored=b'H_P_SSID=tplink_TESTCOOKIE', order='curl', mss=1460, first=None, verbose=False):
    b = b'------------------------528ae0mTrYHRkC1fp3zyN8'
    part = b'--'+b+b'\r\nContent-Disposition: form-data; name="firmware"; filename="build1-dump.bin"\r\nContent-Type: application/octet-stream\r\n\r\n'
    body = part+new+b'\r\n--'+b+b'--\r\n'
    h = [b'Host: 192.0.2.27', b'User-Agent: Mozilla/5.0', b'Accept: */*', b'Referer: http://192.0.2.27/', b'Cookie: '+cookie_hdr,
         b'Content-Length: %d' % len(body), b'Content-Type: multipart/form-data; boundary='+b]
    if order == 'browser': h = [h[0], h[5], h[6], h[1], h[2], h[3], h[4]]
    head = b'POST /httpupg.cgi?cmd=fw_upgrade HTTP/1.1\r\n'+b'\r\n'.join(h)+b'\r\n\r\n'
    fl = bytearray(b'\xff'*0x200000); fl[0x8000:0x8000+len(stock)] = stock
    mu = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_BIG_ENDIAN)
    for a, n in ((0xBF000000, 0x20000), (0xBFC00000, 0x100000), (0xB4000000, 0x200000), (0xBF700000, 0x1000), (0xBF800000, 0x4000)): mu.mem_map(phys(a), n)
    W = lambda a, x: mu.mem_write(phys(a), bytes(x)); w32 = lambda a, v: W(a, struct.pack('>I', v & 0xFFFFFFFF)); r32 = lambda a: struct.unpack('>I', mu.mem_read(phys(a), 4))[0]
    W(0xBFC00000, fl[:0x100000]); W(0xB4000000, fl); W(0xBF000400, fl[0x8720:0xAD14]); W(0xBF0189D0, fl[0xAD10:0xAD10+0x5560])
    W(0xBF00E87C, struct.pack('>4I', 0xBFC10FF8, 0xBF0196E4, 0xBF0196B8, 0xBF01970C))
    CONN = 0xBF01E000; ip = bytes([10, 200, 10, 194])
    W(0xBF00F700+0x24, b'\x01'); w32(0xBF00F700+0x24+0x20, CONN); w32(CONN, 1); w32(CONN+0x2B0, -1); W(CONN+4+0x298, ip)
    w32(0xBF0110C4, 0xBFC3C688); w32(0xBF0109B8, -1); w32(0xBF0110D0, 1); W(0xBF018244, ip); W(0xBF001478, stored+b'\0')
    log = {'tx': bytearray(), 'pages': 0, 'erase': 0, 'write': 0, 'printf': [], 'closed': 0, 'reboot': 0}
    def st(a):
        x = bytes(mu.mem_read(phys(a), 100)); return x.split(b'\0')[0].decode('latin1').strip()
    def ret(v=0): mu.reg_write(UC_MIPS_REG_V0, v); mu.reg_write(UC_MIPS_REG_PC, mu.reg_read(UC_MIPS_REG_RA))
    def tx(*_):
        x = bytes(mu.mem_read(phys(mu.reg_read(A[1])), mu.reg_read(A[2]))); log['tx'].extend(x); log['pages'] += x.startswith(b'HTTP/1.1'); ret()
    def erase(*_):
        s, e = mu.reg_read(A[1]), mu.reg_read(A[2]); log['erase'] += e-s+1; assert s >= 0x100, 'erase outside staging'; W(0xB4000000+s*4096, b'\xff'*4096*(e-s+1)); ret()
    def write(*_):
        src, dst, n = (mu.reg_read(r) for r in A); log['write'] += n
        if n: W(dst, mu.mem_read(phys(src), n))
        ret()
    def pr(*_): log['printf'].append(st(mu.reg_read(A[0]))); ret()
    def closed(*_): log['closed'] += 1; ret()
    def save(*_): log['reboot'] = 1; ret()
    for a, f in ((0xBFC38544, tx), (0xBF01939C, erase), (0xBF019044, write), (0xBFC11604, pr), (0xBFC386AC, closed), (0xBFC511FC, save), (0xBF018E58, lambda *_: ret(0))):
        mu.hook_add(UC_HOOK_CODE, f, begin=a, end=a); mu.hook_add(UC_HOOK_CODE, f, begin=phys(a), end=phys(a))
    def login_page(*_): log['pages'] += 1; log['tx'].extend(b'logonInfo'); ret()
    mu.hook_add(UC_HOOK_CODE, login_page, begin=0xBFC3F510, end=0xBFC3F510); mu.hook_add(UC_HOOK_CODE, login_page, begin=phys(0xBFC3F510), end=phys(0xBFC3F510))
    data = head+body; first = first or mss; segs = [data[:first]]+[data[i:i+mss] for i in range(first, len(data), mss)]
    for i, sg in enumerate(segs):
        W(0xBF800000, sg); mu.reg_write(UC_MIPS_REG_SP, 0xBF01F800); mu.reg_write(UC_MIPS_REG_RA, 0xBF700000)
        for r, v in zip(A, (1, 0xBF800000, len(sg))): mu.reg_write(r, v)
        mu.emu_start(0xBF01CBC8, 0xBF700000, timeout=30_000_000)
        assert phys(mu.reg_read(UC_MIPS_REG_PC)) == phys(0xBF700000), hex(mu.reg_read(UC_MIPS_REG_PC))
        if log['closed']: break
    staged = bytes(mu.mem_read(phys(0xB4100000), len(new)))
    hdr = bytes(mu.mem_read(phys(0xB4008000), 16))
    t = bytes(log['tx']); kind = 'login page' if b'logonInfo' in t else 'other/none'
    print(f"{order:8} mss={mss} first={first} segs {i+1}/{len(segs)} pages={log['pages']} ({kind}) erased={log['erase']} written={log['write']} staged_ok={staged==new} old_header_cleared={hdr==bytes(16)} counter={r32(0xBF0013E0)} closed={log['closed']}")
    print('   console:', list(dict.fromkeys(log['printf']))[:6])
    return staged == new
if __name__ == '__main__':
    run(); run(first=len(b'')+380); run(order='browser'); run(cookie_hdr=b'H_P_SSID=wrong')
