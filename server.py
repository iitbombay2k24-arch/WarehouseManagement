import http.server
import re
from contextlib import closing
import socketserver
import json
import sqlite3
import urllib.parse
import os
import books
import billing
import factory

PORT = 3000
DB_FILE = 'warehouse.db'

def dict_factory(cursor, row):
    d = {}
    for idx, col in enumerate(cursor.description):
        d[col[0]] = row[idx]
    return d

class APIServer(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        if os.path.basename(self.translate_path(self.path)).lower() == 'customers.txt':
            return self.send_error(404)
        return super().send_head()

    def accounts(self):
        # This app has no account authentication. Keep financial data local.
        host = self.headers.get("Host", "")
        if (self.client_address[0] != "127.0.0.1" or
            host.split(":")[0] not in ("localhost", "127.0.0.1") or
            self.headers.get("Origin", "http://"+host) != "http://"+host or
            self.headers.get("X-Warehouse") != "books"):
            return self.send_error(403)
        mime = "application/json"
        try:
            data = None
            if self.command == "POST":
                size = int(self.headers.get("Content-Length", 0))
                books.check(0 < size <= 50000000, "Check upload size")
                data = json.loads(self.rfile.read(size))
                books.check(isinstance(data, dict), "Invalid upload")
            if self.path == "/accounts/factory":
                body = json.dumps(billing.handle(data,staff=factory.OWNER)).encode()
            elif self.path == "/accounts/scan" and data:
                body = json.dumps({"text":billing.scan(data["image"])}).encode()
            elif self.path == "/accounts/bills":
                body = json.dumps(billing.handle(data)).encode()
            elif self.path.startswith("/accounts/proof/"):
                body = billing.handle(photo=int(self.path.split("/")[-1]))
                mime = "application/octet-stream"
            elif self.path == "/accounts/excel" and data:
                body = books.workbook(data["rows"])
                mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            elif self.path == "/accounts/backup":
                body = books.journal(attachment="backup")
                mime = "application/octet-stream"
            elif self.path.startswith("/accounts/file/"):
                body = books.journal(attachment=int(self.path.split("/")[-1]))
                mime = "application/octet-stream"
            elif self.path == "/accounts":
                body = json.dumps(books.journal(data)).encode()
            else:
                return self.send_error(404)
            self.send_response(200)
        except (ValueError, KeyError, TypeError, books.InvalidOperation) as error:
            self.send_response(400)
            body = json.dumps({"error": str(error)}).encode()
        except (OSError, sqlite3.Error):
            self.send_response(503)
            body = b'{"error":"Accounts unavailable. Check database access."}'
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith('/accounts'):
            return self.accounts()
        if self.path == '/api/all':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            
            conn = sqlite3.connect(DB_FILE)
            conn.row_factory = dict_factory
            cursor = conn.cursor()
            
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
            tables = [row['name'] for row in cursor.fetchall()]
            
            data = {}
            for table in tables:
                cursor.execute(f"SELECT * FROM {table}")
                rows = cursor.fetchall()
                # Attempt to parse JSON strings back to lists/dicts if needed, or just return as is
                for r in rows:
                    for k, v in r.items():
                        if isinstance(v, str) and (v.startswith('[') or v.startswith('{')):
                            try:
                                r[k] = json.loads(v)
                            except:
                                pass
                data[table] = rows
                
            conn.close()
            self.wfile.write(json.dumps(data).encode('utf-8'))
        else:
            # Serve static files (the frontend)
            super().do_GET()

    def do_POST(self):
        if self.path.startswith('/accounts'):
            return self.accounts()
        if self.path.startswith('/api/'):
            collection = self.path.split('/')[-1]
            content_length = int(self.headers.get('Content-Length', 0))
            if content_length == 0:
                self.send_response(400)
                self.end_headers()
                return
                
            post_data = self.rfile.read(content_length)
            items = json.loads(post_data.decode('utf-8'))
            
            if collection == "putaway":
                if not isinstance(items, dict) or not isinstance(items.get("bin"), str) or not re.fullmatch(r"[A-Za-z0-9 _.-]{1,40}", str(items.get("bin", "")).strip()):
                    return self.send_error(400, "Invalid location")
                try:
                    with closing(sqlite3.connect(DB_FILE, timeout=10)) as conn, conn:
                        conn.row_factory = sqlite3.Row
                        conn.execute("BEGIN IMMEDIATE")
                        if "putaway" not in {r[1] for r in conn.execute("PRAGMA table_info(receiving)")}:
                            conn.execute("ALTER TABLE receiving ADD COLUMN putaway TEXT")
                        changed = conn.execute(
                            "UPDATE receiving SET putaway=? WHERE id=? AND status='Passed' AND COALESCE(putaway,'')=''",
                            (items["bin"].strip(), items.get("id")))
                        if changed.rowcount != 1:
                            raise ValueError("Receipt unavailable")
                        rows = [dict(r) for r in conn.execute("SELECT * FROM receiving")]
                except (sqlite3.Error, ValueError):
                    return self.send_error(409, "Receipt unavailable")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(rows).encode())
                return
            if not isinstance(items, list):
                items = [items]
            
            if collection == "recent_pages":
                # Older browser histories have missing or repeated placeholder IDs.
                unique = {}
                for page in items:
                    route = page.get("route") if isinstance(page, dict) else None
                    if isinstance(route, str) and route:
                        unique.setdefault(route, dict(page, id=route))
                if items and not unique:
                    return self.send_error(400, "Invalid navigation history")
                items = list(unique.values())[:10]

            conn = sqlite3.connect(DB_FILE, timeout=10)
            try:
                with conn:
                    cursor = conn.cursor()

                    # Include DDL in the transaction. Concurrent navigation updates
                    # must never see a missing table or replace it during an insert.
                    cursor.execute("BEGIN IMMEDIATE")
                    cursor.execute(f"DROP TABLE IF EXISTS {collection}")

                    if len(items) > 0:
                        # Preserve optional fields even when the first row lacks them.
                        columns = []
                        for k in dict.fromkeys(key for row in items for key in row):
                            if k == 'id': columns.append("id TEXT PRIMARY KEY")
                            else: columns.append(f"{k} TEXT")

                        if not any('id' in row for row in items):
                            columns.append("id TEXT PRIMARY KEY")

                        cursor.execute(f"CREATE TABLE {collection} ({', '.join(columns)})")

                        for item in items:
                            for k, v in item.items():
                                if isinstance(v, (dict, list)): item[k] = json.dumps(v)
                                elif v is not None: item[k] = str(v)

                            keys = ", ".join(item.keys())
                            placeholders = ", ".join(["?"] * len(item))
                            values = tuple(item.values())
                            cursor.execute(f"INSERT INTO {collection} ({keys}) VALUES ({placeholders})", values)
            except sqlite3.Error as exc:
                self.log_error("Write rolled back for %s: %s", collection, exc)
                return self.send_error(409 if isinstance(exc, sqlite3.IntegrityError) else 503,
                                       "Warehouse write rolled back")
            finally:
                conn.close()

            self.send_response(201)
            self.end_headers()
            self.wfile.write(json.dumps({"status": "success", "count": len(items)}).encode('utf-8'))

    def do_DELETE(self):
        if self.path.startswith('/api/'):
            parts = self.path.split('/')
            collection = parts[2]
            item_id = urllib.parse.unquote(parts[3]) if len(parts) > 3 else None
            
            if item_id:
                conn = sqlite3.connect(DB_FILE)
                cursor = conn.cursor()
                try:
                    cursor.execute(f"DELETE FROM {collection} WHERE id = ?", (item_id,))
                    conn.commit()
                except Exception as e:
                    print(e)
                conn.close()
                
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"status": "deleted"}).encode('utf-8'))

if __name__ == '__main__':
    with socketserver.TCPServer(("127.0.0.1", PORT), APIServer) as httpd:
        print(f"==================================================")
        print(f"MASSIVE BACKEND API & DATABASE SERVER RUNNING")
        print(f"Listening at http://localhost:{PORT}")
        print(f"==================================================")
        httpd.serve_forever()
