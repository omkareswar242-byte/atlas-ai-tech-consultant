"""One local workspace. Every state transition uses a short SQLite transaction."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def path():
    return Path(os.getenv("ATLAS_DB", str(ROOT / "runtime" / "atlas.sqlite3")))

@contextmanager
def session(write=False):
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(file, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        if write:
            con.execute("BEGIN IMMEDIATE")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def initialize():
    with session() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, title TEXT, url TEXT, sections TEXT,
          origin TEXT, active INTEGER, digest TEXT, stamp TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value INTEGER);
        INSERT OR IGNORE INTO meta VALUES('revision',0);
        CREATE TABLE IF NOT EXISTS escalations(id TEXT PRIMARY KEY, question TEXT, evidence TEXT,
          reason TEXT, status TEXT, answer TEXT, reviewer TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS emails(id TEXT PRIMARY KEY, payload TEXT, draft TEXT, review TEXT,
          created TEXT, reviewed TEXT);
        CREATE TABLE IF NOT EXISTS streaks(category TEXT PRIMARY KEY, count INTEGER);
        CREATE TABLE IF NOT EXISTS outbox(email_id TEXT PRIMARY KEY, body TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS scopes(project TEXT, version INTEGER, meeting TEXT, parent TEXT,
          transcript TEXT, result TEXT, changes TEXT, reviewer TEXT, approved_at TEXT, created TEXT,
          PRIMARY KEY(project,version), UNIQUE(project,meeting));
        CREATE TABLE IF NOT EXISTS crawl(url TEXT PRIMARY KEY, state TEXT, attempts INTEGER, detail TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, status TEXT, summary TEXT, updated TEXT);
        """)
        if not db.execute("SELECT 1 FROM meta WHERE key='seeded'").fetchone():
            for article in json.loads((ROOT/'data/knowledge/seed.json').read_text(encoding='utf8')):
                put_article(db, article, "snapshot")
            db.execute("INSERT INTO meta VALUES('seeded',1)")

def put_article(db, article, origin, digest="", stamp=""):
    db.execute("INSERT OR REPLACE INTO articles VALUES(?,?,?,?,?,1,?,?,?)",
               (article['id'], article['title'], article['url'], json.dumps(article['sections']),
                origin, digest, stamp, now()))
    db.execute("UPDATE meta SET value=value+1 WHERE key='revision'")
