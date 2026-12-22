"""Client for the switch API. usage: api.py system|ports|vlans|macs, or a change: api.py port port=3 enabled=0; vlan id=20 name=lab members=00000c tagged=0; save; restart   (SWITCH_URL or SWITCH_HOST picks the switch; the key comes from api.key and is never printed)"""
import hashlib, hmac, json, os, pathlib, secrets, sys, urllib.request
class Api:
    def __init__(self, base, key): self.base, self.key, self.client, self.n, self.nonce = base.rstrip('/'), key, secrets.token_hex(8), 0, None
    def raw(self, url, method='GET', body=b''):
        with urllib.request.urlopen(urllib.request.Request(self.base + url, headers={'User-Agent': 'tplink-api', **({'Content-Type': 'application/x-www-form-urlencoded'} if body else {})}, method=method, data=body if method == 'POST' else None), timeout=15) as r: return json.loads(r.read())
    def sign(self, path, method='GET'):
        self.n += 1; url = f'/api/v1/{path}{"&" if "?" in path else "?"}c={self.client}&n={self.n:08x}'
        return url + '&s=' + hmac.new(self.key, f'{method} {url}\n{self.nonce}'.encode(), hashlib.sha256).hexdigest()
    def post(self, path, body=b'', /, **kw): return self.get(path + ('?' + '&'.join(f'{k}={v}' for k, v in kw.items()) if kw else ''), 'POST', body)
    def get(self, path, method='GET', body=b''):
        if not self.nonce: self.nonce = self.raw('/api/v1/hello')['nonce']
        for _ in range(2):
            r = self.raw(self.sign(path, method), method, body)
            if r.get('error') != 'unauthorized': return r
            self.nonce = r['nonce']         # the switch restarted or renewed its nonce
        raise PermissionError('wrong API key')
    def macs(self): return [m for p in range(9) for m in self.get(f'macs?p={p}')['macs']]
if __name__ == '__main__':
    root = pathlib.Path(__file__).resolve().parent.parent; env = root / '.env'
    host = next((l.split('=', 1)[1].strip() for l in env.read_text().splitlines() if l.startswith('SWITCH_HOST=')), '') if env.exists() else ''
    a = Api(os.environ.get('SWITCH_URL', f'http://{host}'), bytes.fromhex((root / 'api.key').read_text())); w = sys.argv[1]
    print(json.dumps(a.macs() if w == 'macs' else a.get(w) if w in ('system', 'ports', 'vlans', 'features', 'update') else a.post(w, **dict(x.split('=', 1) for x in sys.argv[2:])), indent=1))
