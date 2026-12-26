import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import server


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(server, "DB_FILE", str(Path(tmp.name) / "test.db"))
        db.start()
        self.addCleanup(db.stop)
        service = HTTPServer(("127.0.0.1", 0), server.APIServer)
        self.addCleanup(service.server_close)
        self.addCleanup(service.shutdown)
        Thread(target=service.serve_forever, daemon=True).start()
        self.port = service.server_port

    def post(self, path, data):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=4)) as client:
            client.request("POST", "/api/" + path, json.dumps(data))
            response = client.getresponse()
            response.read()
            return response.status

    def query(self, sql):
        with closing(sqlite3.connect(server.DB_FILE, timeout=1)) as db:
            return db.execute(sql).fetchall()

    def test_recent(self):
        pages = [{"route": r, "id": None} for r in ["#a", "#b", "#a"]]
        self.assertEqual(self.post("recent_pages", pages), 201)
        self.assertEqual(self.query("SELECT id FROM recent_pages ORDER BY id"), [("#a",), ("#b",)])

    def test_rollback(self):
        self.assertEqual(self.post("products", [{"id": "old"}]), 201)
        self.assertEqual(self.post("products", [{"id": "a"}]*2), 409)
        self.assertEqual(self.query("SELECT id FROM products"), [("old",)])
        self.assertEqual(self.post("products", [{"id": "new"}]), 201)

    def test_location(self):
        rows = [{"id":"1","status":"Pending"},{"id":"2","status":"Passed"}]
        self.assertEqual(self.post("receiving", rows), 201)
        for key, status in [("1",409),("2",200),("2",409)]:
            self.assertEqual(self.post("putaway", {"id":key,"bin":"Z1"}), status)
        self.assertEqual(self.query("SELECT putaway FROM receiving ORDER BY id"), [(None,),("Z1",)])
