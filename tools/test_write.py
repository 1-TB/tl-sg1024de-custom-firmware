"""Settings changes against a running emulator: agreement with the stock pages, refusals, undo by restart, saving. usage: SWITCH_URL=http://127.0.0.1:PORT test_write.py"""
import http.cookiejar, os, pathlib, re, sys, time, urllib.parse, urllib.request
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
key = bytes.fromhex((ROOT / 'api.key').read_text()); bad = 0; a = Api(B, key)
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info, flush=True)
pw = re.search(r"^SWITCH_PASSWORD='(.*)'$", (ROOT.parent / 'tplink-unifi-bridge/.env').read_text(), re.M)[1]
def login():
    global op; op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); op.addheaders = [('User-Agent', 'Mozilla/5.0'), ('Referer', B + '/')]
    op.open(B + '/logon.cgi', urllib.parse.urlencode({'username': 'admin', 'password': pw, 'cpassword': '', 'logon': 'Login'}).encode(), 9).read()
web = lambda p: op.open(B + p, None, 9).read().decode('latin1').replace('\n', '')
arr = lambda t, k: [int(x, 0) for x in re.search(k + r':\[([^\]]*)\]', t)[1].split(',') if x.strip()]
port = lambda n: a.get('ports')['ports'][n - 1]
def vlans(): return {v['id']: (v['name'], v['members'], v['tagged']) for v in a.get('vlans')['vlans']}
def refused(what, path, /, **kw):
    before = (a.get('vlans'), [(p['enabled'], p['speedSetting'], p['flowControl'], p['pvid']) for p in a.get('ports')['ports']]); r = a.post(path, **kw)
    after = (a.get('vlans'), [(p['enabled'], p['speedSetting'], p['flowControl'], p['pvid']) for p in a.get('ports')['ports']]); check('refused: ' + what, 'error' in r and before == after, r)
LOG = os.environ['EMU_LOG']
def flash_ops(): return [int(x) for x in re.findall(r'\[reset \d+ at \d+ ms, (\d+) flash operations\]', open(LOG, errors='replace').read())]
def wait_restart(old):
    end = time.time() + 25
    while time.time() < end:
        try:
            if a.raw('/api/v1/hello')['nonce'] != old: a.nonce = None; login(); return True
        except OSError: pass
        time.sleep(0.4)
    return False
login(); start = port(5)
# changes match what the stock pages then show
r = a.post('port', port=5, enabled=0); check('disable a port, undo timer starts', r == {'ok': 1, 'undoIn': 60} and port(5)['enabled'] == 0 and arr(web('/PortSettingRpm.htm'), 'state')[4] == 0, r)
a.post('port', port=5, enabled=1); check('enable it again', port(5)['enabled'] == 1)
for i, s in enumerate(['auto', '10half', '10full', '100half', '100full', '1000']):
    fc = int(s == '1000'); r = a.post('port', port=5, speed=s, flowControl=fc); page = web('/PortSettingRpm.htm'); check(f'speed {s}', 'ok' in r and port(5)['speedSetting'] == s and port(5)['flowControl'] == fc and arr(page, 'spd_cfg')[4] == i + 1, (r, port(5), arr(page, 'spd_cfg')[4]))
refused('flow control at a fixed speed', 'port', port=5, speed='100full', flowControl=1)
check('other ports unchanged', all(p['speedSetting'] == 'auto' and p['enabled'] for p in a.get('ports')['ports'] if p['port'] != 5))
refused('VLAN while 802.1Q is off', 'vlan', id=20, name='lab', members='c', tagged='0'); check('turn 802.1Q on', 'ok' in a.post('vlan/mode', on=1) and vlans() == {1: ('Default', 0xFFFFFF, 0)}, vlans())
r = a.post('vlan', id=20, name='lab', members='80000d', tagged='800001'); t = web('/Vlan8021QRpm.htm')
check('add a VLAN', vlans().get(20) == ('lab', 0x80000D, 0x800001) and arr(t, 'vids') == [1, 20] and arr(t, 'tagMbrs')[1] == 0x800001 and arr(t, 'untagMbrs')[1] == 0xC, (r, vlans()))
r = a.post('pvid', port=3, id=20); check('port VLAN', port(3)['pvid'] == 20 and arr(web('/Vlan8021QPvidRpm.htm'), 'pvids')[2] == 20, r)
check('take the port out of VLAN 1', 'ok' in a.post('vlan', id=1, name='Default', members='fffffb', tagged='0') and vlans()[1][1] == 0xFFFFFB)
refused('removing a port whose own VLAN this is', 'vlan', id=20, name='lab', members='800009', tagged='800001'); refused('leaving a port in no VLAN', 'vlan', id=1, name='Default', members='0ffffb', tagged='0') if vlans()[20][1] >> 20 & 1 else None
refused('port VLAN that does not exist', 'pvid', port=4, id=99); refused('port VLAN without membership', 'pvid', port=9, id=20); refused('tagged outside members', 'vlan', id=30, name='x', members='1', tagged='2'); refused('empty VLAN', 'vlan', id=30, name='x', members='0', tagged='0')
for n, p, kw in [('port 0', 'port', dict(port=0, enabled=0)), ('port 25', 'port', dict(port=25, enabled=0)), ('enabled=2', 'port', dict(port=1, enabled=2)), ('bad speed', 'port', dict(port=1, speed='1001')), ('no change given', 'port', dict(port=1)), ('VLAN 4095', 'vlan', dict(id=4095, name='x', members='1', tagged='0')),
    ('long name', 'vlan', dict(id=30, name='x' * 15, members='1', tagged='0')), ('markup in name', 'vlan', dict(id=30, name='%3Cb%3E', members='1', tagged='0')), ('deleting VLAN 1', 'vlan/delete', dict(id=1)), ('huge number', 'pvid', dict(port='99999999999', id=1)), ('bad undo time', 'port', dict(port=1, enabled=0, undo=4)), ('unknown call', 'nothing', {})]: refused(n, p, **kw)
u = a.sign('port?port=7&enabled=0', 'POST'); check('a change sent as GET is refused', a.raw(u).get('error') == 'unauthorized' and port(7)['enabled'] == 1)
u = a.sign('port?port=7&enabled=0', 'POST'); a.raw(u, 'POST'); a.post('port', port=7, enabled=1); check('replayed change is refused', a.raw(u, 'POST').get('error') == 'unauthorized' and port(7)['enabled'] == 1)
check('delete a VLAN, its ports return to VLAN 1', 'ok' in a.post('vlan/delete', id=20) and vlans() == {1: ('Default', 0xFFFFFF, 0)} and port(3)['pvid'] == 1, (vlans(), port(3)['pvid']))
n = 0
for i in range(2, 40): n += 'ok' in a.post('vlan', id=i, name=f'v{i}', members='1', tagged='1')
check('table holds 32 VLANs, then refuses', n == 31 and len(vlans()) == 32, n)
# nothing confirmed so far: the timer must bring everything back
nonce = a.raw('/api/v1/hello')['nonce']; a.post('port', port=6, enabled=0, undo=5); check('unconfirmed changes are undone by a restart', wait_restart(nonce) and a.get('vlans') == {'enabled': 0, 'vlans': []} and all(port(x)['enabled'] and port(x)['speedSetting'] == 'auto' for x in (5, 6)) and a.get('ports')['undoIn'] == 0)
check('no flash write before confirmation', flash_ops() == [4], flash_ops())
a.post('port', port=6, enabled=0); a.post('vlan/mode', on=1); a.post('vlan', id=20, name='lab', members='c', tagged='0'); r = a.post('save'); check('save stops the timer', r == {'ok': 1, 'undoIn': 0} and a.get('ports')['undoIn'] == 0, r)
nonce = a.raw('/api/v1/hello')['nonce']; a.post('port', port=8, enabled=0); r = a.post('restart')
check('saved settings survive a restart, later unsaved ones do not', wait_restart(nonce) and port(6)['enabled'] == 0 and port(8)['enabled'] == 1 and vlans().get(20) == ('lab', 12, 0), (r, vlans()))
check('one save, written once', 2000 < flash_ops()[1] < 3000, flash_ops())
sys.exit(bad > 0)
