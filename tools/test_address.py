"""Address change, factory reset and closed doors of the image without TP-Link's pages. usage: EMU_ALIAS=10.99.0.27,10.99.0.50 SWITCH_URL=http://127.0.0.1:PORT test_address.py doors|undo|save|reset"""
import os, pathlib, sys, time, urllib.error, urllib.request
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
a = Api(B, bytes.fromhex((ROOT / 'api.key').read_text())); bad = 0; mode = sys.argv[1]
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info, flush=True)
def status(path, data=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(B + path, data=data), timeout=5) as r: return r.status
    except urllib.error.HTTPError as e: return e.code
def back(old):
    end = time.time() + 30
    while time.time() < end:
        try:
            if a.raw('/api/v1/hello')['nonce'] != old: a.nonce = None; return True
        except OSError: pass
        time.sleep(0.4)
def where():
    for _ in range(8):
        try: s = a.get('system'); return s['ip'], s['mask'], s['gateway'], s['dhcp']
        except OSError: a.nonce = None; time.sleep(1)
OLD = ('10.99.0.27', '255.255.255.0', '10.99.0.1', 1); NEW = ('10.99.0.50', '255.255.255.0', '10.99.0.1', 0); new = dict(dhcp=0, address=NEW[0], mask=NEW[1], gateway=NEW[2])
check('starts with DHCP', where() == OLD, where()); nonce = a.raw('/api/v1/hello')['nonce']
if mode == 'doors':
    check('the web manager is the start page', status('/') == 200 and status('/ui') == 200)
    import gzip; page = urllib.request.urlopen(a.base + '/ui', timeout=20).read(); src = (pathlib.Path(__file__).parent.parent / 'web/index.html').read_text(); check('web manager is served intact', gzip.decompress(page) == ''.join(l.strip() + '\n' for l in src.splitlines() if l.strip() and not l.startswith('// ')).encode())
    for p in ('/logon.cgi', '/PortSettingRpm.htm', '/MacTableRpm.htm?p=0', '/Menu.htm', '/httpupg.cgi?cmd=fw_upgrade', '/conf_restore.cgi', '/config_back.cgi', '/reset.cgi', '/reboot.cgi', '/help/IpSettingHelpRpm.htm', '/usr_account_set.cgi'): check('gone: ' + p, status(p) == 404 and status(p, b'x=1') == 404)
    for n in (80, 81, 300, 1000): q = '&'.join(f'a{i}=1' for i in range(n)); check(f'{n} parameters', status('/x?' + q) == 404 and status('/x', q.encode()) == 404)
    time.sleep(3); check('still the same start', a.raw('/api/v1/hello')['nonce'] == nonce); f = (pathlib.Path(__file__).parent.parent / os.environ['IMG']).read_bytes()
    check('Easy Smart protocol gets no socket', f[0x3D8D4:0x3D8D8].hex() == '2402ffff')
if mode in ('undo', 'save'):
    for what, kw in {'dhcp=2': dict(dhcp=2), 'no address': dict(dhcp=0), '300': new | dict(address='10.99.0.300'), 'five parts': new | dict(address='10.99.0.5.1'), 'mask with a hole': new | dict(mask='255.0.255.0'), 'mask /32': new | dict(mask='255.255.255.255'), 'broadcast address': new | dict(address='10.99.0.255'), 'network address': new | dict(address='10.99.0.0'),
        'multicast': new | dict(address='224.0.0.5', gateway='0.0.0.0'), 'gateway elsewhere': new | dict(gateway='10.98.0.1'), 'gateway is the switch': new | dict(gateway=NEW[0])}.items(): r = a.post('ip', **kw); check('refused: ' + what, 'error' in r and r['undoIn'] == 0, r)
    r = a.post('ip', **new, undo=10 if mode == 'undo' else 60); check('answer arrives before the move', r.get('ok') == 1, r)
if mode == 'undo': time.sleep(4); check('moved', where() == NEW); check('an unconfirmed move is undone', back(nonce) and where() == OLD)
if mode == 'save':
    r = a.post('save'); check('too early to save', 'not active yet' in r.get('error', ''), r); time.sleep(4); check('moved', where() == NEW); r = a.post('save'); a.post('restart'); check('a saved address survives a restart', r.get('ok') == 1 and back(nonce) and where() == NEW, r)
    r = a.post('ip', dhcp=1); check('back to DHCP', r.get('ok') == 1, r); time.sleep(6); check('DHCP address', where() == OLD, where())
if mode == 'reset':
    a.post('name', name='abc'); a.post('vlan/mode', on=1); a.post('save'); r = a.post('reset'); check('reset needs erase=1', 'error' in r, r); a.post('name', name='unsaved'); r = a.post('reset', erase=1)
    check('factory reset, also with unsaved changes', r.get('ok') == 1 and back(nonce) and where() == OLD and a.get('system')['name'] == 'TL-SG1024DE' and a.get('vlans')['enabled'] == 0, r)
sys.exit(bad > 0)
