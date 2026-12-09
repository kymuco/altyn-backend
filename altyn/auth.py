"""Persistent local account/session repository. No plaintext credentials in SQLite."""
import hashlib
import hmac
import secrets
import time
from contextlib import closing
from .store import Store

ROLES=("admin","manager","worker","master","instructor")
ITERATIONS=600_000
SESSION_TTL=12*60*60
def _derive(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),salt,ITERATIONS)
def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()

class Accounts:
    def __init__(self,store=None):
        self.store=store or Store()
        with closing(self.store.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS accounts (
                username TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL,
                role TEXT NOT NULL, employee_id TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires REAL NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS sessions_user ON sessions(username)")
    def provision(self,username,password,role,employee_id=None):
        if not username or len(username)>128 or username.strip()!=username:
            raise ValueError("INVALID_USERNAME")
        if not 12<=len(password)<=256: raise ValueError("PASSWORD_LENGTH_12_TO_256")
        if role not in ROLES or (role=="worker")!=bool(employee_id):
            raise ValueError("INVALID_ROLE_OR_EMPLOYEE")
        if role=="worker" and employee_id not in self.store.load()[1]["employees"]:
            raise ValueError("UNKNOWN_EMPLOYEE")
        salt=secrets.token_bytes(16)
        digest=_derive(password,salt)
        with closing(self.store.connect()) as db, db:
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,digest=excluded.digest,role=excluded.role,employee_id=excluded.employee_id",(username,salt,digest,role,employee_id))
            db.execute("DELETE FROM sessions WHERE username=?",(username,))
    def list_role(self,role):
        if role not in ROLES: raise ValueError("INVALID_ROLE")
        with closing(self.store.connect()) as db:
            rows=db.execute("SELECT username FROM accounts WHERE role=? ORDER BY username",(role,)).fetchall()
        return [row[0] for row in rows]
    def login(self,username,password):
        with closing(self.store.connect()) as db:
            row=db.execute("SELECT salt,digest,role FROM accounts WHERE username=?",(username,)).fetchone()
        salt,digest,role=row or (bytes(16),bytes(32),None)
        if not hmac.compare_digest(_derive(password,salt),digest) or row is None:
            return None
        token=secrets.token_urlsafe(32)
        now=time.time()
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # A concurrent password or role change must not admit a stale login.
            current=db.execute("SELECT salt,digest,role FROM accounts WHERE username=?",(username,)).fetchone()
            if current!=row: return None
            db.execute("DELETE FROM sessions WHERE expires<=?",(now,))
            db.execute("INSERT INTO sessions VALUES(?,?,?)",(_token_hash(token),username,now+SESSION_TTL))
        return {"access_token":token,"token_type":"bearer","role":role,"expires_in":SESSION_TTL}
    def identify(self,token):
        if not token or len(token)>256: return None
        with closing(self.store.connect()) as db:
            row=db.execute("SELECT a.username,a.role,a.employee_id FROM sessions s JOIN accounts a ON a.username=s.username WHERE s.token_hash=? AND s.expires>?",(_token_hash(token),time.time())).fetchone()
        if not row: return None
        return dict(username=row[0],role=row[1],employee_id=row[2])
    def logout(self,token):
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM sessions WHERE token_hash=?",(_token_hash(token),))
