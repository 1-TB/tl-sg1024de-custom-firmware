"""API tests against a running emulator: signing, replay, and agreement with the stock web pages. usage: SWITCH_URL=http://127.0.0.1:PORT test_api.py"""
import gzip, json, http.cookiejar, os, pathlib, re, sys, time, urllib.parse, urllib.request
from api import Api
ROOT = pathlib.Path(__file__).resolve().parent.parent; B = os.environ['SWITCH_URL']; assert '127.0.0.1' in B, 'emulator only'
key = bytes.fromhex((ROOT / 'api.key').read_text()); bad = 0
def check(name, ok, info=''):
    global bad; bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else info)
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); op.addheaders = [('User-Agent', 'Mozilla/5.0'), ('Referer', B + '/')]
def web(path, data=None): return op.open(B + path, data, 15).read()
denied = lambda r: r.get('error') == 'unauthorized' and len(r) == 4
a = Api(B, key); good = a.get('system'); check('signed request', good['mac'].count(':') == 5 and good['firmware'].startswith('1.0.0 Build 20230616'), good)
check('no signature', denied(a.raw('/api/v1/system')) and denied(a.raw('/api/v1/system?x=1')))
u = a.sign('vlans'); check('fresh signature works once', 'vlans' in a.raw(u)); check('replay is refused', denied(a.raw(u)))
u = a.sign('vlans'); check('changed path', denied(a.raw(u.replace('vlans', 'ports')))); check('changed counter', denied(a.raw(re.sub(r'n=0', 'n=1', u)))); check('changed client', denied(a.raw(re.sub(r'c=.', 'c=' + ('0' if u.split('c=')[1][0] != '0' else '1'), u))))
check('changed signature', all(denied(a.raw(u[:i] + ('0' if u[i] != '0' else '1') + u[i + 1:])) for i in (-64, -33, -1))); check('failed attempts do not burn the counter', 'vlans' in a.raw(u))
check('uppercase, short and long signatures', denied(a.raw(a.sign('vlans').replace('&s=', '&s=A')[:-1])) and denied(a.raw(a.sign('vlans')[:-1])) and denied(a.raw(a.sign('vlans') + '0')))
check('parameter added after signing', denied(a.raw(a.sign('macs?p=0') + '&p=1')))
w = Api(B, bytes(32))
try: w.get('system'); check('wrong key', False)
except PermissionError: check('wrong key', True)
z = Api(B, key); z.nonce = '0' * 32; check('wrong nonce', denied(z.raw(z.sign('system')))); check('unknown path', a.get('nothing') == {'error': 'not found'}); check('bad page number', a.get('macs?p=9') == {'error': 'not found'})
old = a.sign('system'); before = a.raw('/api/v1/hello')['nonce']; a2 = [Api(B, key) for _ in range(12)]
check('12 more clients all get in', all(x.get('system') == good for x in a2)); after = a.raw('/api/v1/hello')['nonce']
check('client table overflow renews the nonce and kills old signatures', before != after and denied(a.raw(old))); check('first client recovers', a.get('system') == good)
login = web('/'); check('stock pages still need a login', b'logonInfo' in login and b'logonInfo' in web('/PortSettingRpm.htm') and denied(json.loads(web('/api/v1/system', b'x=1'))))
pw = re.search(r"^SWITCH_PASSWORD='(.*)'$", (ROOT.parent / 'tplink-unifi-bridge/.env').read_text(), re.M)[1]
web('/logon.cgi', urllib.parse.urlencode({'username': 'admin', 'password': pw, 'cpassword': '', 'logon': 'Login'}).encode()); check('stock login still works', b'Menu.htm' in web('/'))
arr = lambda t, k: [int(x, 0) for x in re.search(k + r':\[([^\]]*)\]', t)[1].split(',') if x.strip()]
def pages():
    web('/qvlanSet.cgi?qvlan_en=1&qvlan_mode=Apply')
    sel = lambda f: '&'.join(f'selType_{p}={f(p)}' for p in range(1, 25))
    web('/qvlanSet.cgi?vid=20&vname=lab&' + sel(lambda p: 0 if p in (3, 4) else 1 if p in (1, 24) else 2) + '&qvlan_add=Add%2FModify'); web('/vlanPvidSet.cgi?pbm=12&pvid=20')
    return [web(x).decode('latin1') for x in ('/PortSettingRpm.htm', '/Vlan8021QRpm.htm', '/Vlan8021QPvidRpm.htm', '/PortStatisticsRpm.htm')]
cfg, vl, pv, st = pages(); P = a.get('ports')['ports']; V = a.get('vlans')
check('port state matches the stock page', [p['enabled'] for p in P] == arr(cfg, 'state')[:24])
speed = {0: (0, 0), 2: (10, 0), 3: (10, 1), 4: (100, 0), 5: (100, 1), 6: (1000, 1)}
ls = arr(st, 'link_status')[:24]; check(f'link and speed match the stock page ({sum(p["link"] for p in P)} linked)', [(p['speed'], p['fullDuplex']) for p in P] == [speed.get(x) for x in ls], (ls, [(p['speed'], p['fullDuplex']) for p in P]))
ids, mem = arr(vl.replace('\n', ''), 'vids'), arr(vl.replace('\n', ''), 'tagMbrs'); un = arr(vl.replace('\n', ''), 'untagMbrs')
check('VLANs match the stock page', V['enabled'] == 1 and [(v['id'], v['tagged'], v['members'] & ~v['tagged']) for v in V['vlans']] == list(zip(ids, mem, un)) and any(v['id'] == 20 and v['name'] == 'lab' for v in V['vlans']), (V, ids, mem, un))
for n in (1, 4, 24):
    c, q = a.get(f'counters?port={n}'), a.get('ports')['ports'][n - 1]; check(f'counters of port {n}', c['port'] == n and len(c) == 13 and len(c['rxSizes']) == len(c['txSizes']) == 7 and q['rxErrors'] == c['crcErrors'] + c['fragments'] + c['jabbers'], c)
check('counters: bad port', all('error' in a.get('counters' + x) for x in ('', '?port=0', '?port=25'))); u0, t0 = a.get('system')['uptime'], time.time(); time.sleep(3); u1 = a.get('system')['uptime'] - u0; check('uptime counts', 0 < u1 < 60, u1)
check('port VLANs match the stock page', [p['pvid'] for p in P] == arr(pv.replace('\n', ''), 'pvids')[:24] and P[2]['pvid'] == 20, ([p['pvid'] for p in P], pv[:600]))
time.sleep(0.2); Q = a.get('ports')['ports']; check('byte counters rise on linked ports only', all((q['rxBytes'] > p['rxBytes']) == bool(p['link']) for p, q in zip(P, Q)))
print('macs', a.macs()); sys.exit(bad > 0)
