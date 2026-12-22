"""Malformed requests must not crash the web server. usage: SWITCH_URL=http://127.0.0.1:PORT EMU_LOG=FILE test_requests.py (emulator only)"""
import os, socket, sys, time
port = int(os.environ['SWITCH_URL'].rsplit(':', 1)[1]); assert '127.0.0.1' in os.environ['SWITCH_URL']; log = os.environ['EMU_LOG']; bad = 0
def send(data, wait=0.4):
    try:
        with socket.create_connection(('127.0.0.1', port), 2) as s: s.settimeout(wait); s.sendall(data); return s.recv(4000)
    except OSError: return b''
alive = lambda: b'nonce' in send(b'GET /api/v1/hello HTTP/1.1\r\nHost: x\r\n\r\n', 2)
H = b' HTTP/1.1\r\nHost: x\r\n'; many = lambda n: b'&'.join(b'a%d=1' % i for i in range(n))
cases = {'POST without Content-Type': b'POST /api/v1/x?a=1' + H + b'Content-Length: 0\r\n\r\n', 'login POST without Content-Type': b'POST /logon.cgi' + H + b'Content-Length: 5\r\n\r\na=1&b',
  'POST without any header': b'POST / HTTP/1.1\r\n\r\n', 'POST without a length': b'POST /' + H + b'Content-Type: text/plain\r\n\r\n', 'GET without any header': b'GET / HTTP/1.1\r\n\r\n', 'no version': b'GET /\r\n\r\n', 'no path': b'GET\r\n\r\n', 'unknown method': b'OPTIONS /' + H + b'\r\n',
  'empty header values': b'POST /' + H + b'Content-Type:\r\nContent-Length:\r\nCookie:\r\n\r\n', 'multipart without boundary': b'POST /' + H + b'Content-Type: multipart/form-data\r\nContent-Length: 4\r\n\r\nabcd', 'multipart, nothing inside': b'POST /httpupg.cgi?cmd=fw_upgrade' + H + b'Content-Type: multipart/form-data; boundary=x\r\nContent-Length: 0\r\n\r\n',
  'negative length': b'POST /' + H + b'Content-Type: text/plain\r\nContent-Length: -1\r\n\r\na=1', 'huge length': b'POST /' + H + b'Content-Type: text/plain\r\nContent-Length: 4294967295\r\n\r\na=1', 'long path': b'GET /' + b'a' * 700 + H + b'\r\n', 'long header': b'GET /' + H + b'Cookie: ' + b'c' * 900 + b'\r\n\r\n',
  '40 parameters': b'GET /x?' + many(40) + H + b'\r\n', '120 parameters': b'GET /x?' + many(120) + H + b'\r\n', '300 parameters': b'GET /x?' + many(300) + H + b'\r\n', '120 form fields': b'POST /' + H + b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: %d\r\n\r\n' % len(many(120)) + many(120), 'binary': bytes(range(256)) * 3}
import itertools
form = lambda path, body, t=b'application/x-www-form-urlencoded': b'POST ' + path + H + b'Content-Type: ' + t + b'\r\nContent-Length: %d\r\n\r\n' % len(body) + body
fields = [b'username=admin', b'password=x', b'cpassword=', b'logon=Login']
for r in range(5):
    for c in itertools.combinations(fields, r): cases['login with ' + (', '.join(x.decode().split('=')[0] for x in c) or 'nothing')] = form(b'/logon.cgi', b'&'.join(c))
cases |= {'GET login': b'GET /logon.cgi' + H + b'\r\n', 'GET login with fields': b'GET /logon.cgi?username=a&password=b&logon=Login' + H + b'\r\n', 'login fields in the URL': form(b'/logon.cgi?username=a&password=b&logon=Login', b'x=1'), 'long user name': form(b'/logon.cgi', b'username=' + b'a' * 250 + b'&password=' + b'b' * 250 + b'&logon=Login'),
  'empty boundary': form(b'/', b'abcd', b'multipart/form-data; boundary='), 'long boundary': form(b'/', b'abcd', b'multipart/form-data; boundary=' + b'x' * 150), 'boundary not found': form(b'/httpupg.cgi?cmd=fw_upgrade', b'abcd', b'multipart/form-data; boundary=zz'), 'configuration restore without login': form(b'/conf_restore.cgi', b'--zz\r\n\r\nabc\r\n--zz--', b'multipart/form-data; boundary=zz')}
assert alive()
for name, data in cases.items():
    n = os.path.getsize(log); send(data); ok = alive(); new = open(log, errors='replace').read()[n:]; ok = ok and '[crash' not in new and '--- stopped' not in new
    if not ok:
        for _ in range(25):
            if alive(): break
            time.sleep(0.4)
    bad += not ok; print('PASS ' if ok else 'FAIL ', name, '' if ok else ' '.join(l for l in new.splitlines() if l.startswith(('[crash', '[reset', '---')))[:200], flush=True)
sys.exit(bad > 0)
