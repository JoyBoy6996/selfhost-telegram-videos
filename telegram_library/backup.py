"""Create private, verified SQLite snapshots while service writers are stopped."""
import argparse
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3


def backup(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    names = ("portal.db", "catalogue.db")
    for name in names:
        if not (source / name).is_file():
            raise FileNotFoundError(source / name)
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        for name in names:
            target = destination / name
            target.touch(mode=0o600, exist_ok=False)
            with closing(sqlite3.connect((source / name).as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(target)) as dst:
                    src.backup(dst)
                    if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise RuntimeError("Backup integrity check failed: " + name)
    except BaseException:
        shutil.rmtree(destination)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    backup(args.source, args.destination)
    print("Verified database snapshots created. Protect this directory.")


if __name__ == "__main__":
    main()
