import contextlib
import io
import json
import os
import stat
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from bewerbungs_agent import cli

class HistoryTest(unittest.TestCase):
    def test_old_schema_migrates_without_losing_records(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'history.sqlite3'
            db=sqlite3.connect(path)
            db.execute('CREATE TABLE applications(ref TEXT PRIMARY KEY, status TEXT, recipient TEXT, subject TEXT, body TEXT, updated TEXT)')
            db.execute("INSERT INTO applications VALUES('123','sent','jobs@example.org','Bewerbung','Text','2026-01-01')")
            db.commit()
            cli.ensure_history_schema(db)
            self.assertEqual(db.execute('SELECT status,action,gmail_id FROM applications WHERE ref=?',('123',)).fetchone(),('sent',None,None))
            db.close()
            output=io.StringIO()
            with contextlib.redirect_stdout(output): cli.show_history(Path(temp))
            self.assertIn('123 | sent',output.getvalue())

    def test_only_pending_entries_can_be_resolved(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp); db=sqlite3.connect(folder/'history.sqlite3')
            cli.ensure_history_schema(db)
            db.executemany('INSERT INTO applications(ref,status) VALUES(?,?)',[('a','pending'),('b','sent'),('c','pending')]); db.commit(); db.close()
            cli.resolve_pending(folder,'a','sent')
            cli.resolve_pending(folder,'c','retry')
            with self.assertRaisesRegex(ValueError, 'Kein pending'):
                cli.resolve_pending(folder,'b','retry')
            with self.assertRaisesRegex(ValueError, 'Kein pending'):
                cli.resolve_pending(folder,'missing','retry')
            db=sqlite3.connect(folder/'history.sqlite3')
            self.assertEqual(db.execute('SELECT ref,status FROM applications ORDER BY ref').fetchall(),[('a','sent'),('b','sent')]); db.close()

    def test_status_does_not_create_database(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            with contextlib.redirect_stdout(io.StringIO()): cli.show_history(folder)
            self.assertFalse((folder/'history.sqlite3').exists())

    @unittest.skipUnless(os.name == "posix", "POSIX file modes")
    def test_run_creates_private_history_and_preserves_existing_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "config.json").write_text(json.dumps({
                "backend": "codex", "profile": "Synthetic profile", "searches": []
            }), encoding="utf-8")
            path = folder / "history.sqlite3"
            previous = os.umask(0o022)
            try:
                with patch.object(cli, "process_jobs"):
                    cli.run(folder, "preview")
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                    # Explicitly granted access on an existing DB must survive.
                    path.chmod(0o640)
                    cli.run(folder, "preview")
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
            finally:
                os.umask(previous)

    @unittest.skipUnless(os.name == "posix", "POSIX symlinks")
    def test_run_does_not_create_history_through_dangling_link(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "config.json").write_text(json.dumps({
                "backend": "codex", "profile": "Synthetic profile", "searches": []
            }), encoding="utf-8")
            target = folder / "missing.sqlite3"
            (folder / "history.sqlite3").symlink_to(target)
            with self.assertRaises(sqlite3.OperationalError):
                cli.run(folder, "preview")
            self.assertFalse(target.exists())
