import importlib.util
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "prepare_offline", Path(__file__).resolve().parents[1] / "scripts/prepare_offline.py"
)
offline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(offline)


class OfflineTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_backup_includes_committed_wal_and_preserves_l4(self):
        source, target = self.root / "source.sqlite3", self.root / "backup.sqlite3"
        text = "  Licenza\nSOFTWARE, variante originale  "
        with closing(sqlite3.connect(source)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE order_lines(description TEXT)")
            db.execute("INSERT INTO order_lines VALUES (?)", (text,))
            db.commit()
            self.assertTrue(Path(str(source) + "-wal").exists())
            result = offline.backup_database(source, target)
        self.assertEqual(result["counts"]["order_lines"], 1)
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("SELECT description FROM order_lines").fetchone()[0], text)
        with self.assertRaises(FileExistsError):
            offline.backup_database(source, target)

    def test_inconsistent_foreign_keys_fail_without_deliverable(self):
        source, target = self.root / "source.sqlite3", self.root / "backup.sqlite3"
        with closing(sqlite3.connect(source)) as db:
            db.executescript(
                "CREATE TABLE parent(id INTEGER PRIMARY KEY);"
                "CREATE TABLE child(parent_id INTEGER REFERENCES parent(id));"
                "INSERT INTO child VALUES (42);"
            )
        with self.assertRaisesRegex(ValueError, "riferimenti"):
            offline.backup_database(source, target)
        self.assertFalse(target.exists())

    def test_copy_excludes_secrets_and_own_output(self):
        source = self.root / "source"
        target = source / "offline" / "delivery"
        target.mkdir(parents=True)
        for name in (".env", ".env.secret", ".env.example", "report.txt"):
            (source / name).write_text(name)
        (target / "previous.txt").write_text("do not recurse")
        offline.copy_tree(source, target, excluded=source / "offline")
        self.assertEqual(
            {p.name for p in target.iterdir()}, {"previous.txt", ".env.example", "report.txt"}
        )

    def test_symbolic_links_cannot_include_external_data(self):
        source, target = self.root / "source", self.root / "target"
        source.mkdir()
        (self.root / "external.txt").write_text("private")
        (source / "linked.txt").symlink_to(self.root / "external.txt")
        with self.assertRaisesRegex(ValueError, "simbolico"):
            offline.copy_tree(source, target)

    def test_checksum_detects_data_changed_in_transit(self):
        path = self.root / "database-copy"
        path.write_bytes(b"original")
        offline.checksum_manifest(self.root)
        expected = (self.root / "SHA256SUMS").read_text().split()[0]
        self.assertEqual(expected, offline.digest(path))
        path.write_bytes(b"corrupt")
        self.assertNotEqual(expected, offline.digest(path))
