"""Limited staff listener. Run behind a private HTTPS proxy, or supply TLS files."""
import argparse
import hashlib
import http.server
import json
import secrets
import ssl
from pathlib import Path
import billing
import books
import factory

HERE=Path(__file__).resolve().parent


def keys():
    path=books.DB.with_name('staff-keys.json')
    return json.loads(path.read_text()) if path.exists() else {}


def access(token):
    return keys().get(hashlib.sha256(token.encode()).hexdigest())


class Staff(http.server.BaseHTTPRequestHandler):
    def reply(self,status,body,mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path=='/':
            return self.reply(200,b'<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Namkeen staff</title><link rel="stylesheet" href="/factory.css"><body data-staff><main id="factory"></main><script src="/factory.js"></script></body></html>','text/html')
        if self.path in ('/factory.js','/factory.css'):
            return self.reply(200,(HERE/self.path[1:]).read_bytes(),'text/javascript' if self.path.endswith('.js') else 'text/css')
        return self.api()

    def do_POST(self):
        return self.api()

    def api(self):
        if self.path!='/staff-api':
            return self.send_error(404)
        actor=access(self.headers.get('Authorization','').removeprefix('Bearer '))
        if not actor or actor[1] not in factory.ROLES:
            return self.reply(403,b'{}')
        try:
            data=None
            if self.command=='POST':
                size=int(self.headers.get('Content-Length',0))
                books.check(0<size<=250000,'Invalid request size')
                data=json.loads(self.rfile.read(size))
                books.check(isinstance(data,dict) and data,'Invalid submission')
            self.reply(200,json.dumps(billing.handle(data,staff=actor)).encode())
        except (KeyError,ValueError,TypeError,IndexError,ArithmeticError) as error:
            self.reply(400,json.dumps({'error':str(error)}).encode())


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--issue',choices=factory.ROLES)
    p.add_argument('--name')
    p.add_argument('--revoke',action='store_true')
    p.add_argument('--cert')
    p.add_argument('--key')
    p.add_argument('--host',default='127.0.0.1')
    p.add_argument('--port',type=int,default=3040)
    p.add_argument('--check',action='store_true',help='Validate configuration without binding a port')
    args=p.parse_args()
    if args.check:
        if args.issue or args.revoke:
            p.error('Check mode cannot issue or revoke credentials')
        if args.cert or args.key:
            if not (args.cert and args.key):
                p.error('Specify both certificate and private key')
            ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(args.cert,args.key)
            print('Certificate and private key loaded')
        elif args.host!='127.0.0.1':
            p.error('Network listener requires certificate and private key')
        else:
            print('Local-only staff backend. Private HTTPS gateway needed for phone access.')
        for name in ('factory.js','factory.css','customers.txt'):
            if not (HERE/name).is_file():
                p.error('Missing '+name)
        print('No listener started and no credentials changed.')
    elif args.issue or args.revoke:
        if not args.name:
            p.error('--name required')
        records={k:v for k,v in keys().items() if v[0]!=args.name}
        if args.issue:
            token=secrets.token_urlsafe(32)
            records[hashlib.sha256(token.encode()).hexdigest()]=[args.name,args.issue]
        books.DB.parent.mkdir(parents=True,exist_ok=True)
        books.DB.with_name('staff-keys.json').write_text(json.dumps(records))
        if args.issue:
            print(token)
    else:
        if args.host!='127.0.0.1' and not (args.cert and args.key):
            p.error('Supply a trusted TLS certificate and key for network use')
        with http.server.ThreadingHTTPServer((args.host,args.port),Staff) as server:
            if args.cert:
                context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(args.cert,args.key)
                server.socket=context.wrap_socket(server.socket,server_side=True)
            server.serve_forever()
