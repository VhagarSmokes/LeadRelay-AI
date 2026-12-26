"""Durable inbox/outbox with atomic database-level message deduplication."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS leads (
        phone TEXT PRIMARY KEY, opted_out INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS messages (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT NOT NULL UNIQUE,
        phone TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL,
        reply TEXT, provider_id TEXT, qualified INTEGER NOT NULL DEFAULT 0,
        crm_status TEXT NOT NULL DEFAULT 'not_required', error TEXT,
        attempts INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, FOREIGN KEY(phone) REFERENCES leads(phone)
    )""",
    """CREATE TABLE IF NOT EXISTS events (
        id TEXT PRIMARY KEY, sid TEXT, kind TEXT NOT NULL,
        detail TEXT NOT NULL, created_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_messages_status ON messages(status, seq)",
    "CREATE INDEX IF NOT EXISTS idx_messages_phone ON messages(phone, seq)",
]

def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class DB:
    def __init__(self, url):
        self.url = url
        self.pg = url.startswith(("postgresql://", "postgres://"))
        if not self.pg and not url.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must be sqlite:/// or postgresql://")
        if not self.pg:
            self.path = url.removeprefix("sqlite:///")

    def connect(self):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            return psycopg.connect(self.url, row_factory=dict_row)
        con = sqlite3.connect(self.path, timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=15000")
        return con

    @contextmanager
    def tx(self, write=False):
        con = self.connect()
        try:
            if write and not self.pg:
                con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def q(self, con, sql, args=()):
        return con.execute(sql.replace("?", "%s") if self.pg else sql, args)

    def init(self):
        with self.tx(True) as con:
            for sql in SCHEMA:
                if self.pg:
                    sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
                self.q(con, sql)
        if not self.pg:
            con = self.connect()
            try:
                con.execute("PRAGMA journal_mode=WAL")
            finally:
                con.close()

    def event(self, con, sid, kind, detail):
        self.q(con, "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
               (uuid4().hex, sid, kind, detail, now()))

    def receive(self, sid, phone, body):
        """Unique SID + insert-on-conflict in the same transaction as queueing."""
        with self.tx(True) as con:
            self.q(con, "INSERT INTO leads VALUES (?, 0, ?) ON CONFLICT(phone) DO NOTHING",
                   (phone, now()))
            if self.pg:
                self.q(con, "SELECT phone FROM leads WHERE phone=? FOR UPDATE", (phone,))
            stop = body.strip().upper() in {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"}
            lead = self.q(con, "SELECT opted_out FROM leads WHERE phone=?", (phone,)).fetchone()
            status = "suppressed" if stop or lead["opted_out"] else "queued"
            row = self.q(con, """INSERT INTO messages
                (sid, phone, body, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(sid) DO NOTHING RETURNING sid""",
                (sid, phone, body, status, now(), now())).fetchone()
            if not row:
                self.event(con, sid, "duplicate", "Existing message ID; no additional work queued")
                return "duplicate"
            if stop:
                self.q(con, "UPDATE leads SET opted_out=1 WHERE phone=?", (phone,))
                self.event(con, sid, "opt_out", "Contact opted out of automated replies")
            elif status == "suppressed":
                self.event(con, sid, "suppressed", "Contact has opted out")
            else:
                self.event(con, sid, "received", "Webhook accepted and durable work queued")
            return status

    def recover(self):
        """Single worker startup. Never automatically repeat an ambiguous SMS send."""
        with self.tx(True) as con:
            for row in self.q(con, "SELECT sid, status FROM messages WHERE status IN ('generating','sending')").fetchall():
                status = "queued" if row["status"] == "generating" else "uncertain"
                self.q(con, "UPDATE messages SET status=?, updated_at=? WHERE sid=?",
                       (status, now(), row["sid"]))
                self.event(con, row["sid"], status, "Recovered interrupted work; manual review required for uncertain delivery")
            for row in self.q(con, "SELECT sid FROM messages WHERE crm_status='syncing'").fetchall():
                self.q(con, "UPDATE messages SET crm_status='review' WHERE sid=?", (row["sid"],))
                self.event(con, row["sid"], "crm_review", "Interrupted CRM request; verify before retry")

    def claim(self):
        with self.tx(True) as con:
            row = self.q(con, """SELECT * FROM messages m WHERE status='queued'
                AND NOT EXISTS (SELECT 1 FROM messages older WHERE older.phone=m.phone
                AND older.seq<m.seq AND older.status IN ('queued','generating','ready','sending'))
                ORDER BY seq LIMIT 1""").fetchone()
            if not row:
                return None
            result = self.q(con, """UPDATE messages SET status='generating',
                attempts=attempts+1, updated_at=? WHERE sid=? AND status='queued'""",
                (now(), row["sid"]))
            if not result.rowcount:
                return None
            self.event(con, row["sid"], "processing", "Worker claimed queued message")
            return dict(row)

    def history(self, phone, before_seq):
        with self.tx() as con:
            rows = self.q(con, """SELECT body, reply FROM messages WHERE phone=? AND seq<?
                AND status='sent' ORDER BY seq DESC LIMIT 8""", (phone, before_seq)).fetchall()
            return [dict(r) for r in reversed(rows)]

    def opted_out(self, phone):
        with self.tx() as con:
            row = self.q(con, "SELECT opted_out FROM leads WHERE phone=?", (phone,)).fetchone()
            return bool(row and row["opted_out"])

    def transition(self, sid, status, kind, detail, **fields):
        allowed = {"reply", "provider_id", "qualified", "crm_status", "error"}
        if not set(fields) <= allowed:
            raise ValueError("Unknown transition field")
        fields = dict(status=status, updated_at=now(), **fields)
        with self.tx(True) as con:
            sql = "UPDATE messages SET " + ", ".join(f"{k}=?" for k in fields) + " WHERE sid=?"
            self.q(con, sql, (*fields.values(), sid))
            self.event(con, sid, kind, detail)

    def claim_send(self, sid):
        """The durable sending state is committed before making an external send."""
        with self.tx(True) as con:
            row = self.q(con, "SELECT * FROM messages WHERE sid=? AND status='ready'", (sid,)).fetchone()
            if not row:
                return None
            if self.pg:
                self.q(con, "SELECT phone FROM leads WHERE phone=? FOR UPDATE", (row["phone"],))
            lead = self.q(con, "SELECT opted_out FROM leads WHERE phone=?", (row["phone"],)).fetchone()
            status = "suppressed" if lead["opted_out"] else "sending"
            res = self.q(con, "UPDATE messages SET status=?, updated_at=? WHERE sid=? AND status='ready'",
                         (status, now(), sid))
            if not res.rowcount:
                return None
            self.event(con, sid, status, "Opt-out checked before send" if status=="suppressed" else "Outbound send intent persisted")
            return dict(row) if status == "sending" else None

    def ready(self):
        with self.tx() as con:
            row = self.q(con, "SELECT sid FROM messages WHERE status='ready' ORDER BY seq LIMIT 1").fetchone()
            return row["sid"] if row else None

    def claim_crm(self):
        with self.tx(True) as con:
            r = self.q(con, "SELECT * FROM messages WHERE crm_status='pending' AND status='sent' ORDER BY seq LIMIT 1").fetchone()
            if not r:
                return None
            result = self.q(con, "UPDATE messages SET crm_status='syncing' WHERE sid=? AND crm_status='pending'", (r["sid"],))
            if not result.rowcount:
                return None
            return dict(r)

    def crm_result(self, sid, status, detail):
        with self.tx(True) as con:
            self.q(con, "UPDATE messages SET crm_status=?, updated_at=? WHERE sid=?", (status, now(), sid))
            self.event(con, sid, "crm_"+status, detail)

    def snapshot(self):
        with self.tx() as con:
            rows = [dict(r) for r in self.q(con, "SELECT * FROM messages ORDER BY seq DESC LIMIT 60").fetchall()]
            events = [dict(r) for r in self.q(con, "SELECT * FROM events ORDER BY created_at DESC, id DESC LIMIT 80").fetchall()]
            count = lambda s: self.q(con, s).fetchone()["n"]
            return {"messages": rows, "events": events, "metrics": {
                "received": count("SELECT COUNT(*) n FROM messages"),
                "sent": count("SELECT COUNT(*) n FROM messages WHERE status='sent'"),
                "duplicates": count("SELECT COUNT(*) n FROM events WHERE kind='duplicate'"),
                "review": count("SELECT COUNT(*) n FROM messages WHERE status IN ('uncertain','failed') OR crm_status='review'"),
                "qualified": count("SELECT COUNT(DISTINCT phone) n FROM messages WHERE qualified=1 AND status='sent'"),
                "crm": count("SELECT COUNT(*) n FROM messages WHERE crm_status='synced'"),
            }}

    def reset(self):
        with self.tx(True) as con:
            for table in ("events", "messages", "leads"):
                self.q(con, f"DELETE FROM {table}")
