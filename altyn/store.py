"""Transactional SQLite state repository; serialized writes and optimistic revision checks."""
import json
import os
import sqlite3
from contextlib import contextmanager, closing

class Store:
    def __init__(self,path=None):
        self.path=path or os.getenv("ALTYN_DB","altyn.db")
        with closing(self.connect()) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, payload TEXT NOT NULL)")
    def connect(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.execute("PRAGMA journal_mode=WAL")
        return db
    def seed(self,state):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO state VALUES(1,0,?)",(json.dumps(state,ensure_ascii=False),))
    def load(self,db=None):
        if db is None:
            with closing(self.connect()) as conn: return self.load(conn)
        row=db.execute("SELECT revision,payload FROM state WHERE id=1").fetchone()
        if row is None: raise LookupError("Import initial data first")
        return row[0],json.loads(row[1])
    @contextmanager
    def edit(self,expected=None):
        db=self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            rev,s=self.load(db)
            if expected is not None and rev!=expected: raise ValueError("STALE_REVISION")
            original=json.dumps(s,ensure_ascii=False,sort_keys=True)
            yield s
            if json.dumps(s,ensure_ascii=False,sort_keys=True)!=original:
                db.execute("UPDATE state SET revision=?,payload=? WHERE id=1",(rev+1,json.dumps(s,ensure_ascii=False)))
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
