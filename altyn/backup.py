"""Create a consistent SQLite backup without replacing an existing destination."""
import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

def backup(source,destination):
    source=Path(source).resolve(strict=True)
    destination=Path(destination)
    if destination.exists() or destination.is_symlink(): raise FileExistsError(destination)
    fd,tmp=tempfile.mkstemp(prefix=".altyn-backup-",dir=destination.parent)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=15)) as src:
            with closing(sqlite3.connect(tmp)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchone()!=("ok",):
                    raise ValueError("BACKUP_INTEGRITY_FAILURE")
                if dst.execute("SELECT COUNT(*) FROM state WHERE id=1").fetchone()!=(1,):
                    raise ValueError("BACKUP_STATE_MISSING")
        # Atomic no-replace publication; both files are on the same filesystem.
        os.link(tmp,destination)
    finally:
        os.unlink(tmp)
    return destination

def main():
    p=argparse.ArgumentParser()
    p.add_argument("destination",type=Path)
    p.add_argument("--db",default=os.getenv("ALTYN_DB","altyn.db"))
    a=p.parse_args()
    print(backup(a.db,a.destination))

if __name__=="__main__":
    main()
