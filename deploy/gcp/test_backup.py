"""Offline tests for backup packaging and restore drills. No GCP or live MongoDB."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import gzip
import os
import sqlite3
import tarfile

import backup
import restore_drill


def _ledger(path: Path, rows=2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE daily (day TEXT PRIMARY KEY, used INTEGER NOT NULL CHECK(used>=0))"
    )
    for index in range(rows):
        conn.execute("INSERT INTO daily VALUES (?, ?)", (f"2026-12-{index+1:02d}", index + 3))
    conn.commit()
    conn.close()


def _fake_dump(archive: Path, compose_dir: Path, runner=None) -> None:
    archive.write_bytes(gzip.compress(b"philoagents-mongo-dump"))
    os.chmod(archive, 0o600)


def _fake_counts(compose_dir: Path, runner=None) -> dict:
    return {"chat_history": 4, "companion_profiles": 2, "recovery_codes": 1}


class BackupAndDrill(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "opt"
        self.dest = Path(tmp.name) / "backups"
        self.ledger = self.root / "ledger" / "daily.sqlite"
        _ledger(self.ledger)
        self.now = datetime(2026, 12, 29, 8, 0, tzinfo=timezone.utc)

    def make_backup(self, **kwargs):
        return backup.create_backup(
            self.root,
            self.dest,
            mongo_dump=_fake_dump,
            mongo_count=_fake_counts,
            now=kwargs.pop("now", self.now),
            keep_count=kwargs.pop("keep_count", 14),
            keep_days=kwargs.pop("keep_days", 14),
            **kwargs,
        )

    def test_backup_packs_sqlite_mongo_and_checksums(self):
        archive = self.make_backup()
        self.assertTrue(archive.is_file())
        sidecar = archive.with_suffix(archive.suffix + ".sha256")
        self.assertEqual(sidecar.read_text().split()[0], backup.sha256_file(archive))
        with tarfile.open(archive, "r:gz") as tar:
            names = tar.getnames()
        self.assertTrue(any(name.endswith("daily.sqlite") for name in names))
        self.assertTrue(any(name.endswith("mongo.archive.gz") for name in names))
        self.assertTrue(any(name.endswith("SHA256SUMS") for name in names))
        self.assertTrue(any(name.endswith("manifest.json") for name in names))

    def test_sqlite_online_backup_copies_live_rows(self):
        source = self.ledger
        live = sqlite3.connect(source)
        live.execute("INSERT INTO daily VALUES ('2026-12-29', 9)")
        live.commit()
        target = self.dest / "copy.sqlite"
        self.dest.mkdir()
        rows = backup.backup_sqlite(source, target)
        live.close()
        copied = sqlite3.connect(target)
        self.assertEqual(rows, 3)
        self.assertEqual(
            copied.execute("SELECT used FROM daily WHERE day='2026-12-29'").fetchone()[0],
            9,
        )
        copied.close()
        self.assertNotEqual(source.read_bytes(), b"")

    def test_retention_removes_expired_archives(self):
        old = self.make_backup(now=self.now - timedelta(days=20), keep_count=14, keep_days=14)
        kept = self.make_backup(now=self.now, keep_count=1, keep_days=14)
        self.assertFalse(old.exists())
        self.assertTrue(kept.exists())
        extras = list(self.dest.glob("philoagents-backup-*.tar.gz"))
        self.assertEqual(extras, [kept])

    def test_restore_drill_reads_isolated_sqlite(self):
        archive = self.make_backup()
        work = self.dest / "drill"
        seen = {}

        def fake_restore(mongo_archive, drill_db):
            seen["db"] = drill_db
            seen["gzip"] = mongo_archive.read_bytes()[:2]
            self.assertTrue(drill_db.startswith("philoagents_drill_"))
            self.assertNotEqual(drill_db, "philoagents")
            return {"chat_history": 4, "companion_profiles": 2, "recovery_codes": 1}

        result = restore_drill.run_drill(
            archive,
            workdir=work,
            production_ledger=self.ledger,
            mongo_restore=fake_restore,
        )
        self.assertEqual(result["sqlite"]["daily_rows"], 2)
        self.assertIn("daily", result["sqlite"]["tables"])
        self.assertEqual(seen["gzip"], b"\x1f\x8b")
        restored = work / "drill-ledger.sqlite"
        self.assertTrue(restored.is_file())
        self.assertNotEqual(restored.resolve(), self.ledger.resolve())
        original = sqlite3.connect(self.ledger)
        self.assertEqual(original.execute("SELECT COUNT(*) FROM daily").fetchone()[0], 2)
        original.close()

    def test_corrupt_archive_and_checksum_are_rejected(self):
        archive = self.make_backup()
        archive.write_bytes(archive.read_bytes()[:-8] + b"deadbeef")
        with self.assertRaises(restore_drill.DrillError):
            restore_drill.run_drill(archive, workdir=self.dest / "bad", skip_mongo=True)

        archive = self.make_backup(now=self.now + timedelta(minutes=1))
        sidecar = archive.with_suffix(archive.suffix + ".sha256")
        sidecar.write_text("0" * 64 + f"  {archive.name}\n")
        with self.assertRaises(restore_drill.DrillError):
            restore_drill.run_drill(archive, workdir=self.dest / "bad2", skip_mongo=True)

    def test_drill_refuses_to_overwrite_production_ledger(self):
        archive = self.make_backup()
        extracted = self.dest / "extract"
        extracted.mkdir()
        restore_drill.verify_sidecar(archive)
        inner = restore_drill.extract_archive(archive, extracted)
        with self.assertRaises(restore_drill.DrillError):
            restore_drill.restore_sqlite(inner / "daily.sqlite", self.ledger, self.ledger)
        with self.assertRaises(restore_drill.DrillError):
            restore_drill.restore_mongo_stream(
                inner / "mongo.archive.gz", self.root, "philoagents"
            )
