import csv
import errno
import hashlib
import hmac
import http.client
import http.server
import io
import json
import os
import secrets
import sqlite3
import sys
import time
import webbrowser
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from views import View, TITLES, login
from warehouse import SCHEMA, initialize, change, require, fields, now

PORT=int(os.environ.get('PORT','3000'))
ROOT=Path(__file__).resolve().parent
DB_FILE=ROOT/'warehouse.db'
SESSIONS={}
EXPORTS=set(SCHEMA)|{'inventory','reports','history','alerts','scorecard'}

def set_password(db,name,password):
    require(12<=len(password)<=256,'Use 12 to 256 characters.')
    salt=secrets.token_bytes(16)
    digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,600000)
    db.execute('INSERT OR REPLACE INTO admin VALUES(?,?,?)',(name,salt,digest))

def verify(db,name,password):
    row=db.execute('SELECT salt,digest FROM admin WHERE name=?',(name,)).fetchone()
    return row and hmac.compare_digest(row[1],hashlib.pbkdf2_hmac('sha256',password.encode(),row[0],600000))

def export(view,kind,query):
    cols,rows,_=view.dataset(kind)
    stream=io.StringIO()
    writer=csv.writer(stream)
    writer.writerow(cols)
    for row in rows:
        if query.lower() in ' '.join(map(str,row)).lower():
            writer.writerow(["'"+str(x) if str(x).lstrip().startswith(('=','+','-','@')) else x for x in row])
    return stream.getvalue().encode('utf-8-sig')

class APIServer(http.server.BaseHTTPRequestHandler):
    def send(self,content,status=200,mime='text/html; charset=utf-8',**headers):
        if isinstance(content,str): content=content.encode()
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        for k,v in headers.items(): self.send_header(k.replace('_','-'),v)
        self.end_headers()
        self.wfile.write(content)

    def redirect(self,path,**headers):
        self.send('',303,Location=path,**headers)

    def do_GET(self):
        port=self.server.server_port
        if self.headers.get('Host') not in (f'localhost:{port}',f'127.0.0.1:{port}'):
            return self.send('Invalid host',403)
        parts=urlsplit(self.path)
        k=parts.path.strip('/')
        q=dict(parse_qsl(parts.query))
        post=self.command=='POST'
        if not post:
            if k=='api/health':
                with closing(sqlite3.connect(DB_FILE)) as probe:
                    probe.execute('SELECT 1 FROM records LIMIT 1')
                return self.send('Namkeen WMS',200,'text/plain')
            if k in ('app.js','index.css'):
                return self.send((ROOT/k).read_bytes(),200,'text/javascript' if k=='app.js' else 'text/css')
            if k in ('','index.html','landing-page/index.html'): k='dashboard'
            if k not in TITLES and k not in ('import','login','backup') and not k.startswith('export/'):
                return self.send('Not found',404)
        cookies=SimpleCookie(self.headers.get('Cookie',''))
        token=cookies['wms'].value if 'wms' in cookies else ''
        session=SESSIONS.get(token)
        if session and session[2]<time.time():
            SESSIONS.pop(token,None)
            session=None
        with closing(sqlite3.connect(DB_FILE,timeout=8)) as db:
            try:
                if post:
                    if self.headers.get('Origin', 'http://'+self.headers['Host'])!='http://'+self.headers['Host']:
                        return self.send('Invalid origin',403)
                    size=int(self.headers.get('Content-Length',0))
                    if not 0<size<=500000: return self.send('Check request size',413)
                    form=dict(parse_qsl(self.rfile.read(size).decode(),keep_blank_values=True))
                    db.execute('BEGIN IMMEDIATE')
                else: db.execute('BEGIN')
                setup=not db.execute('SELECT 1 FROM admin').fetchone()
                if post and k in ('setup','login'):
                    name=form.get('name','').strip()
                    password=form.get('password','')
                    if setup and k=='setup':
                        require(0<len(name)<=80,'Enter a username.')
                        set_password(db,name,password)
                        db.commit()
                    elif not verify(db,name,password):
                        return self.send(login(setup,'Check your login details.'),401)
                    token=secrets.token_urlsafe(32)
                    SESSIONS[token]=(name,secrets.token_hex(24),time.time()+28800)
                    return self.redirect('/dashboard',Set_Cookie=f'wms={token}; Path=/; HttpOnly; SameSite=Strict')
                if not session:
                    if post or k=='backup' or k.startswith('export/'): return self.send(login(setup,'Sign in again.'),401)
                    return self.send(login(setup))
                user,csrf,_=session
                if post:
                    if form.get('csrf')!=csrf: return self.send('Reload the page and try again.',403)
                    if k=='logout':
                        SESSIONS.pop(token,None)
                        return self.redirect('/',Set_Cookie='wms=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict')
                    rev=db.execute('SELECT COALESCE(MAX(id),0) FROM history').fetchone()[0]
                    require(str(rev)==form.get('rev'),'Records changed. Reload and check the latest values before saving.')
                    if k=='settings':
                        require(verify(db,user,form['current']),'Current password is incorrect.')
                        set_password(db,user,form['password'])
                        db.execute("INSERT INTO history(at,actor,action,details) VALUES(?,?,?,?)",(now(),user,'Password updated',''))
                        db.commit()
                        SESSIONS.clear()
                        return self.redirect('/')
                    if k=='import':
                        reader=csv.DictReader(io.StringIO(form['csv'].lstrip('\ufeff')))
                        require(reader.fieldnames==fields('products'),'Use the specified CSV header.')
                        rows=list(reader)
                        require(0<len(rows)<=500,'Import 1 to 500 rows at a time.')
                        for row in rows:
                            require(None not in row and None not in row.values(),'Invalid column count.')
                            change(db,user,dict(row,kind='products',op='add'))
                        k='products'
                    else:
                        change(db,user,dict(form,kind=k))
                    rev=db.execute('SELECT MAX(id) FROM history').fetchone()[0]
                    db.commit()
                    return self.redirect(f'/{k}?saved={rev}')
                view=View(db,user,csrf)
                if k=='backup':
                    snapshot=dict(exported=now(),records=list(view.rows.values()),activity=view.dataset('history')[1])
                    return self.send(json.dumps(snapshot,ensure_ascii=False,indent=2),200,'application/json',
                                     Content_Disposition='attachment; filename="warehouse-records.json"')
                if k.startswith('export/'):
                    kind=k.split('/')[1]
                    if kind not in EXPORTS: return self.send('Not found',404)
                    return self.send(export(view,kind,q.get('q','')),200,'text/csv; charset=utf-8',
                                     Content_Disposition=f'attachment; filename="{kind}.csv"')
                return self.send(view.page('dashboard' if k=='login' else k,q))
            except (ValueError,KeyError,csv.Error) as err:
                db.rollback()
                if session and k in (set(TITLES)|{'import'}):
                    return self.send(View(db,*session[:2]).page(k,{},str(err)),422)
                return self.send(login(not db.execute('SELECT 1 FROM admin').fetchone(),str(err)),422)
            except sqlite3.Error:
                db.rollback()
                return self.send('Database unavailable. Check the database and retry.',503)

    do_POST=do_GET

def is_running(port):
    client = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
    try:
        client.request('GET', '/api/health')
        response = client.getresponse()
        return response.status == 200 and response.read(32) == b'Namkeen WMS'
    except (OSError, http.client.HTTPException):
        return False
    finally:
        client.close()


class WMSServer(http.server.ThreadingHTTPServer):
    # Windows permits two listeners on the same port with SO_REUSEADDR.
    allow_reuse_address = os.name != 'nt'


def main(open_browser=False):
    os.chdir(ROOT)
    for port in range(PORT, min(PORT + 10, 65536)):
        url = f'http://localhost:{port}/dashboard'
        try:
            server = WMSServer(('127.0.0.1', port), APIServer)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE and getattr(exc, 'winerror', None) not in (10013, 10048):
                raise
            if not is_running(port):
                continue
            print(f'WMS is already running at {url}', flush=True)
            if open_browser:
                webbrowser.open(url)
            return
        with server:
            with closing(sqlite3.connect(DB_FILE)) as db:
                initialize(db)
            print(f'Namkeen WMS ready at {url}', flush=True)
            print('Keep this window open. Press Ctrl+C to stop WMS.', flush=True)
            if open_browser:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    raise SystemExit('No available WMS port. Set PORT to a free local port.')


if __name__ == '__main__':
    main('--open' in sys.argv)
