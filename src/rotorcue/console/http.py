"""HTTP JSON transport for the single screening station."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from .desk import COMMANDS


class BadInput(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def read_json(headers, stream):
    kind = headers.get('Content-Type', '').partition(';')[0].lower().strip()
    if kind != 'application/json':
        raise BadInput(415, 'expected application/json')
    if headers.get('Transfer-Encoding'):
        raise BadInput(400, 'streamed bodies are not supported')
    length = headers.get('Content-Length', '')
    if not length.isascii() or not length.isdecimal() or len(length) > 9:
        raise BadInput(411, 'provide content length')
    limit = int(length)
    if limit > 2_097_152:
        raise BadInput(413, 'calibration request too large')
    data = stream.read(limit)
    if len(data) != limit:
        raise BadInput(400, 'incomplete request')
    try:
        return json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BadInput(400, 'invalid JSON payload') from exc


def dispatch(desk, method, address, data):
    path = urlsplit(address).path
    if method == 'GET' and path == '/healthz':
        return 200, {'service': 'rotorcue', 'state': 'ready'}
    if method == 'GET' and path == '/routes':
        return 200, {'GET': ['/healthz', '/routes'], 'POST': [f'/api/{op}' for op in COMMANDS]}
    if not path.startswith('/api/') or path[5:] not in COMMANDS:
        return 404, {'error': 'unknown route'}
    if method != 'POST':
        return 405, {'error': 'use POST for station actions'}
    try:
        return 200, desk.act(path[5:], data())
    except BadInput as exc:
        return exc.status, {'error': str(exc)}
    except (ValueError, KeyError, TypeError) as exc:
        return 422, {'error': str(exc)}


def listener(host, port, desk):
    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            status, document = dispatch(desk, self.command, self.path,
                                        lambda: read_json(self.headers, self.rfile))
            payload = json.dumps(document, sort_keys=True).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        do_GET = respond
        do_POST = respond

        def log_message(self, message, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
