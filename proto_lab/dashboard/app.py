"""Local-only PIO control panel. Run with Windows Python for COM ports."""
import sys
sys.dont_write_bytecode = True

import argparse
import json
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from instrument import measure, regression
from profiles import build, CARDS, ROOT, PENDING

HERE = Path(__file__).resolve().parent
lock = threading.Lock()


def ports():
    try:
        from serial.tools.list_ports import comports
    except ImportError:
        return []
    return [{'id':p.device, 'name':p.description} for p in comports()
            if 'bluetooth' not in p.description.lower()]


def catalog():
    rows = {}
    for line in (ROOT / 'PROTOCOL_PLAN.md').read_text(encoding='utf8').splitlines():
        if line.startswith('| ') and line[2:4].isdigit():
            cells = [x.strip() for x in line.strip('|').split('|')]
            if len(cells) >= 7:
                rows[int(cells[0])] = cells[2:6]
    cards = {}
    for n, (name, kind, scope, fields) in CARDS.items():
        t = build(n)
        cards[n] = dict(name=name, kind=kind, scope=scope, fields=fields,
                        size=t.prog.size, suite=n in (10,12,13))
    for n, name in PENDING.items():
        cards[n] = dict(name=name, plan=rows[n])
    prior = []
    for line in (ROOT/'RESULTS.md').read_text(encoding='utf8').splitlines():
        if line.startswith('| 20'):
            prior.append([x.strip() for x in line.strip('|').split('|')])
    return dict(cards=cards, prior=prior, order=list(cards), ports=ports())


def execute(req):
    n = req['n']
    if type(n) is not int or n not in CARDS:
        raise ValueError('No interactive program for this protocol')
    mode = req['mode']
    if mode not in ('rtl', 'board', 'suite'):
        raise ValueError('Invalid run mode')
    port, la = '', ''
    if mode != 'rtl':
        port, la = req['port'], req.get('la', '')
        available = {p['id'] for p in ports()}
        if port not in available or la and (la not in available or la == port):
            raise ValueError('Check the ESP32 and optional analyzer ports, then refresh.')
    if mode == 'suite':
        result = regression(n, port)
    else:
        result = measure(build(n, req.get('args')), port, la)
        result['args'] = req.get('args')
    result.update(time=datetime.now().astimezone().isoformat(timespec='seconds'),
                  port=port, la=la, name=CARDS[n][0])
    return result


class Handler(BaseHTTPRequestHandler):
    def send_data(self, data, mime='application/json', status=200):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self):
        if not self.local():
            return self.send_error(403)
        if self.path == '/api':
            return self.send_data(catalog())
        if self.path == '/ports':
            return self.send_data(dict(ports=ports()))
        files = {'/':('index.html','text/html'), '/app.js':('app.js','application/javascript'),
                 '/style.css':('style.css','text/css')}
        if self.path not in files:
            return self.send_error(404)
        name, mime = files[self.path]
        self.send_data((HERE/name).read_bytes(), mime)

    def do_POST(self):
        if (not self.local() or self.path != '/run' or self.headers.get('X-PIO') != '1'
                or self.headers.get('Origin') != 'http://' + self.headers['Host']):
            return self.send_error(403)
        if not lock.acquire(False):
            return self.send_data({'error':'Another transaction is active.'},status=409)
        try:
            size = int(self.headers['Content-Length'])
            if not 0 < size < 2048:
                raise ValueError('Invalid request length')
            result = execute(json.loads(self.rfile.read(size)))
        except (Exception, SystemExit) as exc:
            return self.send_data({'error':str(exc) or type(exc).__name__},status=400)
        finally:
            lock.release()
        self.send_data(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--no-browser', action='store_true')
    opt = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1',opt.port), Handler) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print('PIO Workbench',url,'   Ctrl+C to stop',flush=True)
        if not opt.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
