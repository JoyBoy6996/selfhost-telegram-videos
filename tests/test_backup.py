import sqlite3
from contextlib import closing
import pytest
from telegram_library.backup import backup

def test_backup_round_trip(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("portal.db", "catalogue.db"):
        with closing(sqlite3.connect(source / name)) as db:
            db.execute("CREATE TABLE example (value TEXT)")
            db.execute("INSERT INTO example VALUES (?)", (name,))
            db.commit()
    target = tmp_path / "backup"
    backup(source, target)
    for name in ("portal.db", "catalogue.db"):
        with closing(sqlite3.connect(target / name)) as db:
            assert db.execute("SELECT value FROM example").fetchone() == (name,)
    with pytest.raises(FileExistsError):
        backup(source, target)

def test_missing_source_does_not_create_backup(tmp_path):
    target = tmp_path / "backup"
    with pytest.raises(FileNotFoundError):
        backup(tmp_path, target)
    assert not target.exists()
