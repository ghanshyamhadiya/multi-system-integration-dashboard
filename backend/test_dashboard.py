"""Run from backend with python -m unittest -v."""
import unittest
from pathlib import Path
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
import models

engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
Session = sessionmaker(bind=engine)
with patch.object(database, "engine", engine):
    import main

HEADER = b"id,name,email\n"
USER = {"id": 1, "name": "Ada", "email": "Ada@example.org"}


class DashboardTest(unittest.TestCase):
    def setUp(self):
        models.Base.metadata.drop_all(engine)
        models.Base.metadata.create_all(engine)
        sessions = patch.object(database, "SessionLocal", Session)
        sessions.start()
        self.addCleanup(sessions.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        get = patch("services.requests.get")
        self.get = get.start()
        self.addCleanup(get.stop)
        self.get.return_value.json.return_value = [USER]

    def upload(self, data, name="private.CSV"):
        return self.client.post("/upload-csv", files={"file": (name, data, "text/csv")})

    def sync(self):
        return self.client.post("/sync-data")

    def merged(self):
        response = self.client.get("/get-merged-data")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_sample_and_repeat(self):
        sample = (Path(__file__).resolve().parents[1] / "example.csv").read_bytes()
        self.assertEqual(self.upload(sample).json()["records_inserted"], 3)
        self.assertEqual(self.upload(sample).json()["records_updated"], 3)
        self.assertEqual(len(self.merged()["data"]), 4)

    def test_validation_and_log_privacy(self):
        for bad in [b"", HEADER, b"id,name,mail\n2,X,private@example.org",
                    b"id,id,name,email\n1,1,A,a@x.io", b"\xff",
                    *[HEADER + row for row in [
                        b"x,A,a@x.io", b"0,A,a@x.io", b"9223372036854775808,A,a@x.io",
                        b"1, ,a@x.io", b"1,A,invalid", b"1,A,a@b..org", b"9007199254740992,A,a@x.io", b"1,A,", b"1,A", b"1,A,a@x.io,X",
                        b'1,"broken,a@x.io', b"1,A,a@x.io\n01,B,b@x.io",
                        b"1,A,a@x.io\n2,B,A@X.IO"]]]:
            with self.subTest(bad=bad):
                self.assertEqual(self.upload(bad).status_code, 422)
        self.assertEqual(self.upload(HEADER, "bad.txt").status_code, 400)
        self.assertEqual(self.upload(b"x" * (main.MAX_BYTES + 1)).status_code, 413)
        self.assertNotIn("private", self.client.get("/logs").text)
        with Session() as db:
            self.assertEqual(db.query(models.User).count(), 0)

    def test_csv_conflict_and_rollback(self):
        self.assertEqual(self.upload(b"\xef\xbb\xbf" + HEADER + b"1,Local,l@x.io").status_code, 200)
        self.get.return_value.json.return_value = [dict(USER, id=3, email="new@x.io"), USER]
        self.assertEqual(self.sync().status_code, 409)
        self.assertEqual(self.upload(HEADER + b"4,New,new@x.io\n2,B,L@X.IO").status_code, 409)
        self.assertTrue(self.merged()["warning"])
        with Session() as db:
            self.assertEqual(db.query(models.User).one().name, "Local")
            self.assertEqual(db.query(models.ImportSource).one().source, "CSV")

    def test_sync_and_merge(self):
        self.assertEqual(self.sync().json()["records_inserted"], 1)
        self.get.return_value.json.return_value = [dict(USER, name="Changed")]
        self.assertEqual(self.sync().json()["records_updated"], 1)
        self.assertEqual(self.upload(HEADER + b"1,Other,o@x.io").status_code, 409)
        self.assertEqual(self.upload(HEADER + b"3,Three,t@x.io").status_code, 200)
        self.get.return_value.json.return_value.append(dict(USER, id="2", email="b@x.io"))
        rows = self.merged()["data"]
        self.assertEqual([u["source"] for u in rows], ["Both", "API", "Database"])
        self.assertEqual(rows[0]["name"], "Changed")
        self.assertEqual(rows[0]["domain"], "example.org")

    def test_update_then_conflict_is_atomic(self):
        self.sync()
        self.upload(HEADER + b"2,Local,b@x.io")
        response = self.upload(HEADER + b"2,Changed,c@x.io\n1,Other,o@x.io")
        self.assertEqual(response.status_code, 409)
        with Session() as db:
            self.assertEqual(db.get(models.User, 2).name, "Local")
        self.assertEqual(self.upload(HEADER + b"2,Changed,c@x.io").status_code, 200)
        self.assertEqual(self.merged()["data"][1]["name"], "Changed")

    def test_legacy(self):
        with Session() as db:
            db.add(models.User(**USER))
            db.commit()
        self.assertEqual(self.sync().json()["records_unchanged"], 1)
        self.get.return_value.json.return_value = [dict(USER, name="Changed")]
        self.assertEqual(self.sync().status_code, 409)

    @patch("services.time.sleep")
    def test_outage(self, sleep):
        self.sync()
        self.get.side_effect = requests.Timeout()
        result = self.merged()
        self.assertTrue(result["warning"])
        self.assertEqual(result["data"][0]["source"], "Database")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])
        self.assertEqual(self.sync().status_code, 502)
        self.assertEqual(self.client.get("/fetch-api-data").status_code, 502)

    def test_bad_upstream(self):
        for bad in [None, [], {}, [USER, USER], [dict(USER, email=None)]]:
            self.get.return_value.json.return_value = bad
            self.assertEqual(self.sync().status_code, 502)
            self.assertTrue(self.merged()["warning"])

    def test_cors(self):
        for origin, status in [("http://localhost:5173", 200), ("https://other.invalid", 400)]:
            result = self.client.options("/sync-data", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST"})
            self.assertEqual(result.status_code, status)

    def test_preview_is_non_persistent_and_rechecks_conflicts(self):
        def preview(data):
            return self.client.post("/preview-csv", files={"file": ("users.csv", data)})

        batch = HEADER + b"".join(f"{i},Name,user{i}@x.io\n".encode() for i in range(1, 8))
        result = preview(batch).json()
        self.assertEqual((result["total"], result["inserted"], len(result["rows"])), (7, 7, 5))
        with Session() as db:
            self.assertEqual(db.query(models.User).count(), 0)
            self.assertEqual(db.query(models.ImportSource).count(), 0)
        self.assertEqual(preview(HEADER).status_code, 422)
        self.sync()
        self.assertEqual(self.upload(batch).status_code, 409)
        self.assertEqual(preview(batch).status_code, 409)

    def test_sync_time_survives_failures_and_uploads(self):
        self.assertIsNone(self.merged()["last_sync"])
        self.sync()
        stamp = self.merged()["last_sync"]
        self.assertTrue(stamp.endswith("+00:00"))
        self.upload(HEADER + b"2,Local,l@x.io")
        self.get.return_value.json.return_value = [dict(USER, id=2)]
        self.assertEqual(self.sync().status_code, 409)
        self.get.return_value.json.return_value = []
        result = self.merged()
        self.assertFalse(result["api_available"])
        self.assertEqual(result["last_sync"], stamp)
