"""Installs the custom firmware on a TL-SG1024DE v7.0, or updates it. Needs only Python 3.8+. TP-Link's firmware is downloaded from TP-Link.
usage: python3 tl-sg1024de-installer.pyz [TP-Link's .zip or .bin] [--switch ADDRESS] [--build-only]"""
import argparse, getpass, hashlib, http.cookiejar, io, os, pathlib, re, secrets, sys, time, urllib.error, urllib.parse, urllib.request, zipfile
import make_update, patchfile, update
from api import Api
PAGE = 'https://www.tp-link.com/us/support/download/tl-sg1024de/v7/#Firmware'
FILE = 'https://static.tp-link.com/upload/firmware/2023/202307/20230721/TL-SG1024DE_V7_1.0.0%20Build%2020230616.zip'
class Stop(Exception): pass
def load(name): return __loader__.get_data(os.path.join(os.path.dirname(__file__), name))
def ask(text, default=''): return input(f'{text}{f" [{default}]" if default else ""}: ').strip() or default
def yes(text): return ask(text + ' Type yes to continue').lower() in ('yes', 'y')

def images(path):
    """every file in it that could be the firmware; path or an open file"""
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z: return [z.read(i) for i in z.infolist() if 900_000 < i.file_size < 1_100_000]
        if isinstance(path, io.BytesIO): return []
        return [path.read_bytes()] if 900_000 < path.stat().st_size < 1_100_000 else []
    except (OSError, zipfile.BadZipFile): return []
def find_stock(given, want):
    here = [pathlib.Path(given).expanduser()] if given else [p for d in (pathlib.Path.cwd(), pathlib.Path.home() / 'Downloads') if d.is_dir() for p in sorted(d.iterdir()) if 'sg1024de' in p.name.lower() and p.suffix.lower() in ('.zip', '.bin')]
    def download():
        print('Downloading TP-Link\'s firmware from tp-link.com ...')
        try:
            with urllib.request.urlopen(urllib.request.Request(FILE, headers={'User-Agent': 'Mozilla/5.0'}), timeout=30) as r: got = images(io.BytesIO(r.read(5_000_000)))
        except OSError as e: print(f'That did not work: {e}'); return None
        return next((d for d in got if hashlib.sha256(d).digest() == want), None)
    tried = bool(given)
    while True:
        for p in here:
            for d in images(p):
                if hashlib.sha256(d).digest() == want: print(f'Found TP-Link\'s firmware in {p}'); return d
        if not tried:
            tried = True; d = download()
            if d: print('Downloaded and checked.'); return d
        elif here: print('That is not firmware 1.0.0 Build 20230616 for the TL-SG1024DE V7.')
        if given: raise Stop('Nothing was changed.')
        print(f'\nDownload "TL-SG1024DE(UN)_V7_1.0.0 Build 20230616" from TP-Link:\n  {PAGE}')
        here = [pathlib.Path(ask('Then enter the path of the downloaded file').strip('"\'')).expanduser()]
def api_key():
    f = pathlib.Path('api.key').resolve()
    if f.exists():
        try: k = bytes.fromhex(f.read_text().strip())
        except ValueError: k = b''
        if len(k) != 32: raise Stop(f'{f} is damaged. Restore it from your backup.')
        print(f'Using your key from {f}'); return k, f, False
    k = secrets.token_bytes(32)
    with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as h: h.write(k.hex() + '\n')
    return k, f, True
def hello(base):
    try: return Api(base, b'').raw('/api/v1/hello').get('nonce')
    except (OSError, ValueError, AttributeError): return None

class Stock:
    """TP-Link's own web pages"""
    def __init__(self, base):
        self.base = base; self.op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); self.op.addheaders = [('User-Agent', 'Mozilla/5.0'), ('Referer', base + '/')]
    def get(self, path, data=None, headers={}, timeout=15):
        with self.op.open(urllib.request.Request(self.base + path, data, headers), timeout=timeout) as r: return r.read().decode('latin1')
    def login(self, user, password):
        self.get('/logon.cgi', urllib.parse.urlencode({'username': user, 'password': password, 'cpassword': '', 'logon': 'Login'}).encode()); return 'Menu.htm' in self.get('/')
    def upload(self, data, timeout=30):
        b = '----------------' + secrets.token_hex(12); head = f'--{b}\r\nContent-Disposition: form-data; name="firmware"; filename="firmware.bin"\r\nContent-Type: application/octet-stream\r\n\r\n'
        return self.get('/httpupg.cgi?cmd=fw_upgrade', head.encode() + data + f'\r\n--{b}--\r\n'.encode(), {'Content-Type': 'multipart/form-data; boundary=' + b}, timeout)

def first_install(base, image, build):
    s = Stock(base); print('This switch runs TP-Link\'s firmware.')
    for _ in range(3):
        if s.login(ask('User name', 'admin'), getpass.getpass('Password (not shown): ')): break
        print('The switch did not accept that.')
    else: raise Stop('No login. Nothing was changed.')
    info = s.get('/SystemInfoRpm.htm')
    if 'TL-SG1024DE 7.0' not in info: raise Stop('This is not a TL-SG1024DE with hardware version 7.0. Installing would break it. Nothing was changed.')
    if '1.0.0 Build 20230616' not in info: raise Stop('The switch runs a different firmware version. Install TP-Link\'s 1.0.0 Build 20230616 on its web page first, then start this again. Nothing was changed.')
    print('Hardware version 7.0 and firmware 1.0.0 Build 20230616: OK')
    r = s.upload(b'JUNK' * 5120)                      # the switch refuses this, which shows that uploads arrive
    if 'Image error' not in r or 'logonInfo' in r: raise Stop('The switch did not answer a test upload as expected. Nothing was changed.')
    print(f'''
Ready to install build {build}.
  - This is unofficial and at your own risk. A failed first installation can make the switch unusable.
  - Everything connected to the switch is offline for about a minute.
  - DO NOT UNPLUG the switch for 2 minutes, even if it looks dead.
  - TP-Link's web page, password and Easy Smart app stop working. You sign in with your key instead.''')
    if not yes('Install?'): raise Stop('Nothing was changed.')
    print('Uploading. Do not unplug the switch ...')
    try: r = s.upload(image, 180)
    except (OSError, ValueError): r = ''               # it may restart before it answers
    if 'Image error' in r or 'logonInfo' in r: raise Stop('The switch refused the upload. Nothing was installed.')
    end = time.time() + 300; time.sleep(5)
    while time.time() < end:
        if hello(base): return
        time.sleep(2)
    raise Stop('The switch does not answer yet. Do not unplug it. It may have a new address: look it up in your router and open it in a browser.\nIf nothing answers after 10 minutes, unplug it for a few seconds and plug it in again.')
def later_update(base, image, key, build):
    a = Api(base, key)
    try: now = update.ok(a.get('update'))
    except PermissionError: raise Stop('The key in api.key does not belong to this switch. Start this in the folder with the right api.key.')
    print(f'This switch runs build {now["build"]} of the custom firmware.')
    if now['state'] != 'confirmed': raise Stop('Its last update is not finished. Open the web manager, System tab, and keep it or go back first.')
    if int(now['image'], 16) == int.from_bytes(image[:4], 'big'): print('It already has this version.'); return
    print(f'\nReady to update to build {build}. Everything connected to the switch is offline for about a minute. If the new version fails, the old one comes back.')
    if not yes('Update?'): raise Stop('Nothing was changed.')
    if now['image'] != now['knownGood']: print('Saving the running version as the one to fall back to (about 2 minutes, the network keeps working) ...'); update.promote(a)
    update.send(a, image); print('Restarting ...'); r = update.wait(a)
    if r['state'] != 'trial' or int(r['image'], 16) != int.from_bytes(image[:4], 'big'): raise Stop('The new version did not start. The old one is running again.')
    print(f'\nBuild {build} is running on trial. Check that your network works: {base}/')
    if yes('Keep it? Otherwise the old version comes back within 10 minutes.'): update.ok(a.post('update/confirm')); print('Kept.')
    else: print('Not kept. To keep it after all, use the System tab of the web manager within 10 minutes.')

def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0]); p.add_argument('firmware', nargs='?', help="TP-Link's .zip or .bin; otherwise it looks in this folder and in Downloads, then downloads it")
    p.add_argument('--switch', help='address of the switch'); p.add_argument('--build-only', action='store_true', help='only write the image, do not touch a switch'); o = p.parse_args()
    patch, build = load('patch.bin'), load('build.txt').decode().strip(); print(f'Custom firmware for the TP-Link TL-SG1024DE v7.0, build {build}\n')
    stock = find_stock(o.firmware, patchfile.stock_hash(patch)); key, keyfile, new = api_key(); image = patchfile.apply(stock, patch, key)
    if new: print(f'Your personal key is in {keyfile}\n  MAKE A BACKUP OF THIS FILE NOW. Without it you cannot get into the switch any more.')
    if o.build_only:
        out = pathlib.Path(f'tl-sg1024de-build{build}.bin').resolve()
        with os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as h: h.write(image)
        print(f'Wrote {out}\nIt contains your key: do not share it.'); return
    base = o.switch or ask('Address of the switch, for example 192.168.0.1'); base = (base if base.startswith('http') else 'http://' + base).rstrip('/')
    if hello(base): later_update(base, image, key, build)
    else:
        try: Stock(base).get('/')
        except OSError: raise Stop(f'Nothing answers at {base}. Check the address. Nothing was changed.')
        if not new and not yes('This installs the key from your existing api.key.'): raise Stop('Nothing was changed.')
        first_install(base, image, build)
        if Api(base, key).get('system').get('build') != int(build): raise Stop('The switch answers, but not as expected.')
        print(f'\nDone. Open {base}/ in a browser and enter this key:\n\n  {key.hex()}\n\nIt is also in {keyfile}. Keep a backup.')
if __name__ == '__main__':
    code = 0
    try: main()
    except (Stop, SystemExit) as e: code = 1 if e.args and e.args[0] else 0; code and print(f'\n{e}')
    except (KeyboardInterrupt, EOFError): code = 1; print('\nStopped.')
    except OSError as e: code = 1; print(f'\nThe connection to the switch failed: {e}')
    if sys.platform == 'win32' and sys.stdin and sys.stdin.isatty(): input('\nPress Enter to close.')
    sys.exit(code)
