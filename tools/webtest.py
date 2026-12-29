"""Test the web converter in headless Chrome: python tools/webtest.py <site> <disk image> [options]
   or try it in your own browser:         python tools/webtest.py <site> --serve

Serves <site> (tools/build-web.sh) on localhost, opens it in headless Chrome with ?test=, which
converts <disk image> through the page, and prints the page's report: time, edition, zip size
and the files' SHA-256. --compare <dir> checks them against a native conversion in <dir>
(osmo.dat after its header, which names the converter's version).
"""
import argparse
import functools
import hashlib
import http.server
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('site')
    ap.add_argument('image', nargs='?')
    ap.add_argument('--serve', action='store_true', help='only serve the site, to open in a browser')
    ap.add_argument('--debug', action='store_true', help='ask for the debug player')
    ap.add_argument('--font', help="a font file to give as \"Apple's fonts\" (Osaka.ttf for the Japanese edition)")
    ap.add_argument('--compare', help='a native conversion of the same image')
    ap.add_argument('--save', help='keep the zip the page made')
    ap.add_argument('--timeout', type=int, default=1200)
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--chrome', default=os.environ.get('CHROME', CHROME))
    ap.add_argument('--chrome-log', help="write Chrome's console and errors to this file")
    a = ap.parse_args()
    site = os.path.abspath(a.site)
    if a.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=site)
        server = http.server.ThreadingHTTPServer(('127.0.0.1', a.port), handler)
        print(f'Open http://127.0.0.1:{a.port}/ in your browser; Ctrl-C stops.')
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if not a.image:
        ap.error('give a disk image, or --serve')
    image = os.path.abspath(a.image)
    report = {}
    done = threading.Event()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kw):
            super().__init__(*args, directory=site, **kw)

        def log_message(self, *args):
            pass

        def do_GET(self):
            what = urllib.parse.urlparse(self.path).path
            if what in ('/test-image', '/test-font') and (what == '/test-image' or a.font):
                with open(image if what == '/test-image' else a.font, 'rb') as f:
                    data = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            super().do_GET()

        def do_POST(self):
            n = int(self.headers.get('Content-Length', 0))
            body = self.rfile.read(n)
            if self.path == '/zip':
                with open(a.save, 'wb') as f:
                    f.write(body)
                self.send_response(204)
                self.end_headers()
                return
            report.update(json.loads(body))
            self.send_response(204)
            self.end_headers()
            done.set()

    server = http.server.ThreadingHTTPServer(('127.0.0.1', a.port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    name = urllib.parse.quote(os.path.basename(image))
    url = f'http://127.0.0.1:{a.port}/index.html?test=/test-image%3Fname%3D{name}&debug={int(a.debug)}&save={int(bool(a.save))}'
    if a.font:
        url += '&font=/test-font%3Fname%3D' + urllib.parse.quote(urllib.parse.quote(os.path.basename(a.font)))
    profile = tempfile.mkdtemp(prefix='webtest-chrome-')
    chrome = subprocess.Popen([a.chrome, '--headless=new', f'--user-data-dir={profile}',
                               '--no-first-run', '--disable-extensions']
                              + (['--enable-logging=stderr', '--v=0'] if a.chrome_log else []) + [url],
                              stdout=subprocess.DEVNULL,
                              stderr=open(a.chrome_log, 'w') if a.chrome_log else subprocess.DEVNULL)
    t = time.time()
    try:
        if not done.wait(a.timeout):
            print(f'no report after {a.timeout} s')
            return 1
    finally:
        chrome.terminate()
        try:
            chrome.wait(10)
        except subprocess.TimeoutExpired:
            chrome.kill()
        server.shutdown()
        shutil.rmtree(profile, ignore_errors=True)
    print('\n'.join(report.get('log', [])))
    if not report.get('ok'):
        print('FAILED:', report.get('error'))
        return 1
    print(f"edition {report['edition']}, {report['secs']} s in the page ({time.time() - t:.0f} s in all), "
          f"zip {report['size'] / 1e6:.1f} MB")
    for k, v in sorted(report['hashes'].items()):
        print(f'  {v[:16]}  {k}')
    if a.compare:
        bad = 0
        for k in ('osmo.dat', 'osmoimg.dat', 'osmomov.dat', 'audio.vox'):
            with open(os.path.join(a.compare, k), 'rb') as f:
                data = f.read()
            if k == 'osmo.dat':     # the header names the converter's version: compare the rest
                n = struct.unpack('<i', data[8:12])[0]
                data, k2 = data[12 + n:], 'osmo.dat body'
            else:
                k2 = k
            same = hashlib.sha256(data).hexdigest() == report['hashes'][k2]
            bad += not same
            print(f"  {k2}: {'same as native' if same else 'DIFFERENT from native'}")
        return 1 if bad else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
