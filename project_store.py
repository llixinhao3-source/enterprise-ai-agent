"""SQLite for the demo, PostgreSQL as the durable shared task ledger."""

import hashlib, os, sqlite3, logging
from contextlib import contextmanager
import workspace

DDL = """
CREATE TABLE IF NOT EXISTS previews(
 id TEXT PRIMARY KEY,owner TEXT,token TEXT,plan TEXT,rev TEXT,status TEXT,
 attempt INTEGER DEFAULT 0,started REAL,video BLOB,receipt TEXT,UNIQUE(owner,token));
CREATE TABLE IF NOT EXISTS alert_models(source TEXT,version INTEGER,stamp TEXT,weights TEXT,report TEXT,PRIMARY KEY(source,version));
CREATE TABLE IF NOT EXISTS alert_history(source TEXT,seq INTEGER,version INTEGER,percent INTEGER,action TEXT,PRIMARY KEY(source,seq));
CREATE TABLE IF NOT EXISTS review_evidence(id TEXT PRIMARY KEY,job TEXT,source TEXT,stamp TEXT,predicted TEXT);
CREATE TABLE IF NOT EXISTS review_samples(id TEXT PRIMARY KEY,pair TEXT UNIQUE,premise TEXT,claim TEXT,label TEXT,purpose TEXT);
CREATE TABLE IF NOT EXISTS model_reviews(job TEXT,source TEXT,at REAL,metrics TEXT);
CREATE INDEX IF NOT EXISTS model_review_source ON model_reviews(source,at);
CREATE TABLE IF NOT EXISTS events(job TEXT,actor TEXT,event TEXT,at REAL);
CREATE TABLE IF NOT EXISTS inference(project TEXT,owner TEXT,key TEXT PRIMARY KEY,usage TEXT,estimate TEXT);
CREATE TABLE IF NOT EXISTS editions(project TEXT,base TEXT,revision INTEGER,body TEXT,PRIMARY KEY(project,base,revision));
CREATE TABLE IF NOT EXISTS template_pins(previous TEXT PRIMARY KEY,source TEXT);
CREATE TABLE IF NOT EXISTS template_drafts(actor TEXT PRIMARY KEY,id TEXT,body TEXT);
CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,at REAL,owner TEXT,flow INTEGER,edition INTEGER,result TEXT,source TEXT,parent TEXT);
CREATE INDEX IF NOT EXISTS requests_source ON requests(source,at);
CREATE INDEX IF NOT EXISTS events_job ON events(job);
CREATE TABLE IF NOT EXISTS knowledge(base TEXT,doc TEXT,rev INTEGER,action TEXT,body TEXT,digest TEXT,expires REAL,actor TEXT,at REAL,impact TEXT,PRIMARY KEY(base,doc,rev));
CREATE TABLE IF NOT EXISTS trials(base TEXT,seq INTEGER,percent INTEGER,actor TEXT,at REAL,reason TEXT,PRIMARY KEY(base,seq));
CREATE TABLE IF NOT EXISTS followups(id TEXT PRIMARY KEY,assistant TEXT,answers TEXT,outcome TEXT,job TEXT,at REAL);
CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY,queued REAL,tries INTEGER DEFAULT 0,after REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS revoked(project TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS registered_models(alias TEXT PRIMARY KEY,route TEXT);
CREATE TABLE IF NOT EXISTS releases(seq INTEGER PRIMARY KEY,policy TEXT,previous TEXT,body TEXT,actor TEXT,action TEXT,at REAL);
CREATE INDEX IF NOT EXISTS releases_previous ON releases(previous,policy);
CREATE TABLE IF NOT EXISTS flow_drafts(id TEXT PRIMARY KEY,actor TEXT UNIQUE,expected TEXT,name TEXT,config TEXT);
CREATE TABLE IF NOT EXISTS assistants(name TEXT PRIMARY KEY,config TEXT);
CREATE TABLE IF NOT EXISTS decisions(job TEXT PRIMARY KEY,reviewer TEXT,approved INTEGER,note TEXT);
CREATE TABLE IF NOT EXISTS credits(job TEXT PRIMARY KEY,period TEXT,alias TEXT,units INTEGER);
CREATE TABLE IF NOT EXISTS checks(job TEXT,revision INTEGER,policy TEXT,category TEXT,passed INTEGER,detail TEXT,at REAL,PRIMARY KEY(job,revision));
CREATE TABLE IF NOT EXISTS feedback(job TEXT PRIMARY KEY,category TEXT,note TEXT,at REAL,resolution TEXT);
CREATE TABLE IF NOT EXISTS drafts(job TEXT,kind TEXT,started REAL,data BLOB,sha TEXT,provider TEXT,PRIMARY KEY(job,kind));
CREATE TABLE IF NOT EXISTS blocked_assets(digest TEXT PRIMARY KEY);
"""


class Postgres:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        return self.conn.execute(sql.replace("?", "%s"), params)


@contextmanager
def transaction(project):
    space = workspace.scope.get()
    identity = hashlib.sha256((space + "/" + project).encode()).hexdigest()[:32]
    dsn = os.getenv("PREVIEW_PG")
    if dsn:
        import psycopg
        from psycopg.rows import dict_row
        from psycopg.sql import SQL, Identifier

        schema = Identifier("preview_" + identity)
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (identity,)
            )
            conn.execute(SQL("CREATE SCHEMA IF NOT EXISTS {}").format(schema))
            conn.execute(SQL("SET LOCAL search_path TO {}").format(schema))
            for stmt in (
                DDL.replace(" REAL", " DOUBLE PRECISION")
                .replace(" BLOB", " BYTEA")
                .split(";")
            ):
                if stmt.strip():
                    if " EXISTS previews(" in stmt or " EXISTS events(" in stmt:
                        stmt = stmt.replace("(", "(rowid BIGSERIAL,", 1)
                    conn.execute(stmt)
            yield Postgres(conn)
        return
    name = workspace.path() + (
        ".preview.db" if project == "cafe-summer" else "." + identity + ".preview.db"
    )
    db = sqlite3.connect(name, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.executescript(DDL)
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def signal(wait=False):
    url = os.getenv("PREVIEW_REDIS")
    if not url:
        return False
    import redis

    try:
        with redis.Redis.from_url(
            url, socket_connect_timeout=0.4, socket_timeout=2
        ) as client:
            name = "preview:v7:ready"
            if wait:
                client.blpop(name, timeout=1)
            else:
                client.pipeline().lpush(name, "1").ltrim(name, 0, 31).expire(
                    name, 30
                ).execute()
        return True
    except redis.RedisError:
        logging.warning("Redis unavailable, using database polling")
        return False
