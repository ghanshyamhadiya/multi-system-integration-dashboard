"""Run from backend with python -m unittest -v."""
import unittest
import manage
from contextlib import closing, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import auth
import schedule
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
        self.client = TestClient(main.app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.client.headers.update({"X-Hub-Request": "1"})
        self.password = "testing-only-very-long"
        with Session() as db:
            db.add(models.Account(username="owner", role="admin",
                                  password_hash=auth.hasher.hash(self.password)))
            db.commit()
        self.assertEqual(self.login("owner").status_code, 200)
        get = patch("services.requests.get")
        self.get = get.start()
        self.addCleanup(get.stop)
        self.get.return_value.json.return_value = [USER]

    def login(self, name, password=None):
        return self.client.post("/login", json={"username": name, "password": password or self.password})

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
        repeat = self.upload(sample).json()
        self.assertEqual(repeat["records_updated"], 0)
        self.assertEqual(repeat["records_unchanged"], 3)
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

    def add_account(self, role="viewer"):
        response = self.client.post("/accounts", json={
            "username": "staff", "password": self.password, "role": role})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("password", response.text)

    def test_login_logout_and_expiry(self):
        session = self.client.cookies.get(auth.COOKIE)
        self.assertEqual(self.client.post("/logout").status_code, 200)
        self.client.cookies.set(auth.COOKIE, session)
        for path in ("/me", "/accounts", "/get-merged-data", "/logs", "/audit", "/schedule",
                     "/fetch-api-data"):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.sync().status_code, 401)
        self.client.cookies.clear()
        response = self.login("owner")
        for flag in ("httponly", "samesite=strict", "secure"):
            self.assertIn(flag, response.headers["set-cookie"].lower())
        with Session() as db:
            db.query(models.LoginSession).update({"expires": 1})
            db.commit()
        self.assertEqual(self.client.get("/me").status_code, 401)

    def test_permissions_and_revocation(self):
        self.add_account()
        admin_token = self.client.cookies.get(auth.COOKIE)
        self.client.cookies.clear()
        self.assertEqual(self.login("staff").status_code, 200)
        self.merged()
        for path in ("/accounts", "/logs", "/audit", "/schedule", "/fetch-api-data"):
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.sync().status_code, 403)
        self.assertEqual(self.upload(HEADER).status_code, 403)
        self.assertEqual(self.client.post("/schedule", json={"minutes": 5}).status_code, 403)
        self.assertEqual(self.client.post("/accounts/owner", json={"role": "viewer"}).status_code, 403)
        with closing(TestClient(main.app, base_url="https://testserver")) as owner:
            owner.headers["X-Hub-Request"] = "1"
            owner.cookies.set(auth.COOKIE, admin_token)
            self.assertEqual(owner.post("/accounts/owner", json={"role": "viewer"}).status_code, 409)
            self.assertEqual(owner.post("/accounts/staff", json={"role": "operator"}).status_code, 200)
            self.assertEqual(self.client.get("/me").status_code, 401)
            self.assertEqual(self.login("staff").status_code, 200)
            self.assertEqual(self.sync().status_code, 200)
            self.assertEqual(self.upload(HEADER + b"5,A,a@x.io").status_code, 200)
            self.assertEqual(self.client.get("/audit").status_code, 403)
            owner.post("/accounts/staff", json={"role": "operator", "enabled": False})
            self.assertEqual(self.client.get("/me").status_code, 401)
            self.assertEqual(self.login("staff").status_code, 401)

    def test_request_checks_and_rate_limit(self):
        self.assertEqual(self.client.post("/sync-data", headers={"Origin": "https://other.invalid"}).status_code, 403)
        self.assertEqual(self.client.post("/sync-data", headers={"X-Hub-Request": ""}).status_code, 403)
        for _ in range(5):
            self.assertEqual(self.login("owner", "incorrect").status_code, 401)
        self.assertEqual(self.login("owner").status_code, 429)
        self.assertNotIn("incorrect", self.client.get("/audit").text)

    def test_scheduler_and_history(self):
        self.assertEqual(self.client.get("/schedule").json()["minutes"], 0)
        self.assertEqual(self.client.post("/schedule", json={"minutes": -1}).status_code, 422)
        self.client.post("/schedule", json={"minutes": 5})
        with Session() as db:
            self.assertIsNone(schedule.synchronize(db, "scheduler", scheduled=True))
            db.get(models.Schedule, 1).next_run = 1
            db.commit()
            self.assertEqual(schedule.synchronize(db, "scheduler", scheduled=True), (1, 0, 0))
            self.assertIsNone(schedule.synchronize(db, "scheduler", scheduled=True))
            db.get(models.Schedule, 1).next_run = 1
            db.commit()
            self.get.return_value.json.return_value = []
            with self.assertRaises(schedule.HTTPException):
                schedule.synchronize(db, "scheduler", scheduled=True)
        self.assertFalse(self.client.get("/schedule").json()["running"])
        self.assertIsNone(self.client.post("/schedule", json={"minutes": 0}).json()["next_run"])
        self.upload(HEADER + b"2,Name,personal@example.com")
        self.upload(HEADER)
        events = self.client.get("/audit").json()["events"]
        self.assertNotIn("personal@example.com", str(events))
        self.assertEqual([e["outcome"] for e in events if e["action"] == "scheduled sync"],
                         ["failed", "started", "success", "started"])
        self.assertEqual(events[0]["outcome"], "failed")
        self.assertEqual(events[1]["action"], "CSV import")

    def test_active_lease_and_recovery(self):
        with Session() as db:
            schedule.claim(db, False, "owner")
        self.assertEqual(self.sync().status_code, 409)
        with Session() as db:
            db.get(models.Schedule, 1).lease_until = 1
            db.commit()
        self.assertEqual(self.sync().status_code, 200)
        self.assertFalse(self.client.get("/schedule").json()["running"])

    def test_audit_cursor(self):
        with Session() as db:
            for i in range(55):
                auth.record(db, "owner", "event", detail=str(i))
            db.commit()
        first = self.client.get("/audit").json()
        self.assertTrue(first["more"])
        cursor = first["events"][-1]["id"]
        second = self.client.get(f"/audit?before={cursor}").json()
        self.assertLess(second["events"][0]["id"], cursor)
        self.assertFalse(second["more"])

    def test_cli_bootstrap_and_password_reset(self):
        with Session() as db:
            db.query(models.Account).delete()
            db.commit()
        with patch("manage.getpass", return_value=self.password), patch.object(database, "engine", engine):
            with patch("sys.argv", ["manage.py", "bootstrap", "owner"]):
                manage.main()
                with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                    manage.main()
            self.assertEqual(self.login("owner").status_code, 200)
            changed = self.password + "-changed"
            with patch("sys.argv", ["manage.py", "reset", "owner"]), patch("manage.getpass", return_value=changed):
                manage.main()
            self.assertEqual(self.client.get("/me").status_code, 401)
            self.assertEqual(self.login("owner", changed).status_code, 200)
            with Session() as db:
                self.assertTrue(db.get(models.Account, "owner").password_hash.startswith("$argon2id$"))

    def test_account_validation_and_audit_privacy(self):
        response = self.client.post("/accounts", json={
            "username": "staff", "password": "too-short", "role": "admin"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("too-short", response.text)
        self.add_account()
        self.assertNotIn(self.password, self.client.get("/audit").text)
        self.assertNotIn("password_hash", self.client.get("/accounts").text)

    def test_stale_admin_cannot_disable_last_admin(self):
        self.add_account("admin")
        with Session() as db:
            db.get(models.Account, "staff").enabled = False
            db.commit()
            with self.assertRaises(auth.HTTPException) as result:
                auth.change_access("owner", auth.Permissions(role="viewer", enabled=False),
                                   user={"username": "staff"}, db=db)
            self.assertEqual(result.exception.status_code, 403)
            self.assertTrue(db.get(models.Account, "owner").enabled)

    def test_probes_and_security_headers(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/health/live").json(), {"status": "ok"})
        response = self.client.get("/health/ready")
        self.assertEqual(response.json(), {"status": "ready"})
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["cache-control"], "no-store")
        with patch("migrate.VERSIONS", ()):
            self.assertEqual(self.client.get("/health/ready").status_code, 503)

    def test_repeat_sync_and_preview_report_actual_changes(self):
        self.sync()
        repeat = self.sync().json()
        self.assertEqual((repeat["records_updated"], repeat["records_unchanged"]), (0, 1))
        self.upload(HEADER + b"2,A,a@x.io\n3,B,b@x.io")
        batch = HEADER + b"2,A,a@x.io\n3,Changed,b@x.io\n4,New,c@x.io"
        preview = self.client.post("/preview-csv", files={"file": ("sample.csv", batch)}).json()
        self.assertEqual([preview[k] for k in ("inserted", "updated", "unchanged")], [1, 1, 1])
        result = self.upload(batch).json()
        self.assertEqual([result["records_" + k] for k in ("inserted", "updated", "unchanged")], [1, 1, 1])
        self.assertIn("1 inserted, 1 updated, 1 unchanged", self.client.get("/audit").text)

    def test_access_revoked_during_network_fetch(self):
        self.add_account("operator")
        self.login("staff")

        def revoke_during_fetch():
            with Session() as db:
                auth.revoke(db, "staff")
                db.commit()
            return [USER]

        self.get.return_value.json.side_effect = revoke_during_fetch
        self.assertEqual(self.sync().status_code, 401)
        with Session() as db:
            self.assertEqual(db.query(models.User).count(), 0)
            self.assertIsNone(db.get(models.SyncState, 1))
            self.assertIsNone(db.get(models.Schedule, 1).lease)
            self.assertEqual(db.query(models.Audit).order_by(models.Audit.id.desc()).first().outcome,
                             "failed")

    def test_role_changed_during_import(self):
        self.add_account("operator")
        self.login("staff")
        parse = main.parse_csv

        def change_role(content):
            with Session() as db:
                db.get(models.Account, "staff").role = "viewer"
                db.commit()
            return parse(content)

        with patch("main.parse_csv", side_effect=change_role):
            self.assertEqual(self.upload(HEADER + b"2,A,a@x.io").status_code, 403)
        with Session() as db:
            self.assertEqual(db.query(models.User).count(), 0)
        self.assertEqual(set(self.client.get("/me").json()), {"username", "role", "enabled"})
