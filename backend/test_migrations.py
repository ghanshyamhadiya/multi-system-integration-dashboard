from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import migrate
import models


class MigrationTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "app.db"
        self.engine = create_engine("sqlite:///" + self.path.as_posix())
        self.addCleanup(self.engine.dispose)

    def test_upgrade_existing_database_and_restore_snapshot(self):
        models.Base.metadata.create_all(self.engine)
        with Session(self.engine) as db:
            db.add(models.User(id=42, name="Test", email="test@example.org"))
            db.add(models.Account(username="owner", password_hash="placeholder", role="admin"))
            db.add(models.Schedule(id=1, minutes=10, next_run=123))
            db.commit()
        snapshot = self.path.with_name("snapshot.db")
        migrate.backup(self.path, snapshot)
        with self.assertRaises(FileExistsError):
            migrate.backup(self.path, snapshot)
        for path in (self.path, snapshot):
            engine = create_engine("sqlite:///" + path.as_posix())
            self.addCleanup(engine.dispose)
            migrate.upgrade(engine)
            migrate.upgrade(engine)
            with Session(engine) as db:
                self.assertEqual(db.get(models.User, 42).name, "Test")
                self.assertEqual(db.get(models.Schedule, 1).minutes, 10)
                self.assertEqual(db.get(models.Account, "owner").role, "admin")
                conn = db.connection()
                self.assertEqual(conn.exec_driver_sql("PRAGMA user_version").scalar(), len(migrate.VERSIONS))
                self.assertIn("ix_login_attempt_actor", [r[1] for r in conn.exec_driver_sql(
                    "PRAGMA index_list(audit_history)")])

    def test_rollback_on_malformed_schema(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE users(id INTEGER PRIMARY KEY, email TEXT)")
        with self.assertRaises((RuntimeError, SQLAlchemyError)):
            migrate.upgrade(self.engine)
        with self.engine.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("PRAGMA user_version").scalar(), 0)
            self.assertEqual(conn.exec_driver_sql("PRAGMA index_list(users)").all(), [])

    def test_refuse_newer_schema(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA user_version = 9999")
        with self.assertRaises(RuntimeError):
            migrate.upgrade(self.engine)
