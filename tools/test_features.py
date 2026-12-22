"""Name, LEDs, loops, IGMP, mirroring, link groups, QoS and cable test against a running emulator: agreement with the stock pages, refusals, undo by restart, saving. usage: SWITCH_URL=http://127.0.0.1:PORT test_features.py"""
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
web = lambda p: op.open(B + p, None, 9).read().decode('latin1')
def var(page, name): return int(re.search(rf'{name}\s*[=:]\s*(\d+)', web(page))[1])
def arr(page, name): return [int(x, 0) for x in re.search(name + r'\s*(?::\[|=\s*new Array\()([^\])]*)[\])]', web(page))[1].replace('\n', '').split(',') if x.strip()]
feat = lambda: {k: v for k, v in a.get('features').items() if k != 'undoIn'}
ok = lambda r: r.get('ok') == 1 and r['undoIn'] > 0
def refused(what, path, **kw): x = feat(); r = a.post(path, **kw); check('refused: ' + what, 'error' in r and feat() == x, r)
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
login(); first = feat(); name0 = a.get('system')['name']
check('starts with the default settings', first['mirrorTo'] == 0 and first['groups'] == [0] * 8 and all(p['limitIn'] == p['limitOut'] == p['stormRate'] == p['stormTypes'] == 0 and p['priority'] == 1 for p in first['ports']), first)
check('same as the stock pages', (first['led'], first['loop'], first['igmp'], first['igmpSuppress'], first['qosMode']) == (var('/TurnOnLEDRpm.htm', 'led'), var('/LoopPreventionRpm.htm', 'lpEn'), var('/IgmpSnoopingRpm.htm', 'state'), var('/IgmpSnoopingRpm.htm', 'suppressionState'), var('/QosBasicRpm.htm', 'qosMode')), first)
def change_all():
    r = a.post('name', name='lab-switch.1'); check('name', ok(r) and a.get('system')['name'] == 'lab-switch.1' and '"lab-switch.1"' in web('/SystemInfoRpm.htm'), r)
    for path, key, page, v in (('led', 'led', '/TurnOnLEDRpm.htm', 'led'), ('loop', 'loop', '/LoopPreventionRpm.htm', 'lpEn')):
        n = 1 - first[key]; r = a.post(path, on=n); check(path, ok(r) and feat()[key] == n == var(page, v), r)
    r = a.post('igmp', on=1 - first['igmp'], suppress=1 - first['igmpSuppress']); check('IGMP', ok(r) and feat()['igmp'] == 1 - first['igmp'] == var('/IgmpSnoopingRpm.htm', 'state') and feat()['igmpSuppress'] == 1 - first['igmpSuppress'] == var('/IgmpSnoopingRpm.htm', 'suppressionState'), r)
    for m in (2, 1, 0): r = a.post('qos', mode=m); check(f'QoS mode {m}', ok(r) and feat()['qosMode'] == m == var('/QosBasicRpm.htm', 'qosMode'), r)
    r = a.post('mirror', to=9, **{'in': '3', 'out': '6'}); f = feat(); check('mirroring', ok(r) and (f['mirrorTo'], f['mirrorIn'], f['mirrorOut']) == (9, 3, 6) and var('/PortMirrorRpm.htm', 'MirrPort') == 9 and arr('/PortMirrorRpm.htm', 'ingress')[:4] == [1, 1, 0, 0] and arr('/PortMirrorRpm.htm', 'egress')[:4] == [0, 1, 1, 0], (r, f))
    r = a.post('group', id=2, ports='f000'); check('link group', ok(r) and feat()['groups'] == [0, 0xF000, 0, 0, 0, 0, 0, 0] and [i + 1 for i, x in enumerate(arr('/PortTrunkRpm.htm', 'portStr_g2')) if x] == [13, 14, 15, 16], r)
    r = a.post('priority', ports='800001', level=4); q = arr('/QosBasicRpm.htm', 'pPri'); check('priority', ok(r) and [p['priority'] for p in feat()['ports']] == q and q[0] == q[23] == 4 and sum(q) == 30, (r, q))
    r = a.post('limit', ports='10', **{'in': 100000, 'out': 640}); p = feat()['ports'][4]; w = arr('/QosBandWidthControlRpm.htm', 'bcInfo'); check('speed limits', ok(r) and (p['limitIn'], p['limitOut']) == (w[12], w[13]) == (100032, 640) and sum(w[:12]) == 0, (r, p, w))
    r = a.post('storm', ports='20', types=5, rate=5000); p = feat()['ports'][5]; w = arr('/QosStormControlRpm.htm', 'scInfo'); check('storm limit', ok(r) and (p['stormRate'], p['stormTypes']) == (w[15], w[16]) and p['stormTypes'] == 5 and abs(p['stormRate'] - 5000) < 64, (r, p, w))
    a.post('limit', ports='1000', **{'in': 6400, 'out': 0}); check('a link group changes as a whole', [p['limitIn'] for p in feat()['ports']][11:17] == [0, 6400, 6400, 6400, 6400, 0]); a.post('limit', ports='1000', **{'in': 0, 'out': 0})
change_all(); changed = feat()
for what, path, kw in [('markup in the name', 'name', dict(name='a%3Cb')), ('empty name', 'name', dict(name='')), ('33 characters', 'name', dict(name='x' * 33)), ('led=2', 'led', dict(on=2)), ('igmp without a value', 'igmp', {}), ('mirroring to itself', 'mirror', dict(to=2, **{'in': '2', 'out': '0'})),
    ('mirroring nothing', 'mirror', dict(to=2, **{'in': '0', 'out': '0'})), ('mirroring to port 25', 'mirror', dict(to=25, **{'in': '1', 'out': '0'})), ('mirroring a group port', 'mirror', dict(to=2, **{'in': '1000', 'out': '0'})), ('mirroring to a group port', 'mirror', dict(to=13, **{'in': '1', 'out': '0'})), ('group of one', 'group', dict(id=3, ports='20')), ('group of five', 'group', dict(id=3, ports='1f0000')),
    ('port in two groups', 'group', dict(id=3, ports='18000')), ('group 9', 'group', dict(id=9, ports='30000')), ('group with a mirrored port', 'group', dict(id=3, ports='300')), ('port speed inside a group', 'port', dict(port=13, speed='100full', flowControl=0)), ('QoS mode 3', 'qos', dict(mode=3)), ('priority 5', 'priority', dict(ports='1', level=5)), ('priority for no port', 'priority', dict(ports='0', level=1)),
    ('limit over 1 Gbps', 'limit', dict(ports='1', **{'in': 1000001, 'out': 0})), ('storm type without a rate', 'storm', dict(ports='1', types=1, rate=0)), ('storm rate without a type', 'storm', dict(ports='1', types=0, rate=5)), ('cable test on port 0', 'cable', dict(port=0))]: refused(what, path, **kw)
a.post('port', port=17, enabled=1, speed='100full', flowControl=0); refused('group with different speeds', 'group', id=3, ports='30000'); a.post('port', port=17, speed='auto'); a.post('vlan/mode', on=1)
r = a.post('vlan', id=20, name='lab', members='1000', tagged='1000'); check('refused: VLAN with half a group', 'error' in r and len(a.get('vlans')['vlans']) == 1, r); a.post('vlan', id=20, name='lab', members='10000', tagged='10000'); refused('group across different VLANs', 'group', id=3, ports='30000'); a.post('vlan/mode', on=0)
r = a.post('cable', port=20); print('cable test in the emulator:', str(r)[:200]); check('cable test answers and changes nothing', ('pairs' in r or 'error' in r) and feat() == changed)
nonce = a.raw('/api/v1/hello')['nonce']; a.post('restart'); check('everything is undone by a restart', wait_restart(nonce) and feat() == first and a.get('system')['name'] == name0, feat()); check('no flash write before saving', flash_ops() == [4], flash_ops())
bad0 = bad; change_all(); a.post('save'); nonce = a.raw('/api/v1/hello')['nonce']; a.post('restart'); w = wait_restart(nonce); now = feat(); check('everything survives save and restart', w and now == changed and a.get('system')['name'] == 'lab-switch.1', {k: (changed[k], now[k]) for k in now if now[k] != changed[k]})
refused('storm limit on a port with a limit in', 'storm', ports='10', types=1, rate=500); refused('limit in on a port with a storm limit', 'limit', ports='20', **{'in': 500, 'out': 0}); r = a.post('limit', ports='20', **{'in': 0, 'out': 6400}); check('limit out next to a storm limit', 'ok' in r and feat()['ports'][5]['limitOut'] == 6400 and feat()['ports'][5]['stormTypes'] == 5, r)
a.post('mirror', to=0); a.post('group', id=2, ports='0'); a.post('storm', ports='20', types=0, rate=0); f = feat(); check('mirroring, group and storm limit off again', f['mirrorTo'] == 0 and f['groups'] == [0] * 8 and f['ports'][5]['stormRate'] == 0 and var('/PortMirrorRpm.htm', 'MirrEn') == 0, f)
sys.exit(bad > 0)
