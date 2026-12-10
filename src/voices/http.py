from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from .desk.contracts import ACTIONS
from .desk.inputs import MAX_JSON, parse_request
from .vault.contracts import Conflict, Missing


def listen(workbench, host, port):
    routes = {f'/api/{name}': getattr(workbench, name) for name in ACTIONS}

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, result):
            data = json.dumps(result, ensure_ascii=False, sort_keys=True).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == '/healthz':
                self._reply(200, {'status': 'ok', 'service': 'caption-vault'})
            elif path == '/routes':
                self._reply(200, {'post': {f'/api/{name}': desc for name, desc in ACTIONS.items()}})
            else:
                self._reply(404, {'error': 'no such archive route'})

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in routes:
                self._reply(404, {'error': 'no such archive route'})
                return
            try:
                length = int(self.headers.get('Content-Length', '-1'))
                if not 1 <= length <= MAX_JSON:
                    raise ValueError('invalid request size')
                body = parse_request(self.rfile.read(length))
                result = routes[path](body)
            except Missing as error:
                self._reply(404, {'error': str(error)})
            except Conflict as error:
                self._reply(409, {'error': str(error)})
            except ValueError as error:
                self._reply(400, {'error': str(error)})
            else:
                self._reply(200, result)

    with ThreadingHTTPServer((host, port), Handler) as server:
        server.serve_forever()
