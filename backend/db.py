import sqlite3, json, time
from pathlib import Path

DB_PATH = Path("data/app.db")

def _conn():
    return sqlite3.connect(DB_PATH)

def doc_exists(doc_id: str) -> bool:
    with _conn() as cx:
        cx.execute("CREATE TABLE IF NOT EXISTS doc_summaries (doc_id TEXT PRIMARY KEY, data TEXT)")
        cur = cx.execute("SELECT 1 FROM doc_summaries WHERE doc_id = ?", (doc_id,))
        return cur.fetchone() is not None

def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as con:
        cur = con.cursor()
        cur.execute("""CREATE TABLE IF NOT EXISTS conversations(
          session_id TEXT, ts REAL, role TEXT, content TEXT)""")
        cur.execute("""CREATE TABLE IF NOT EXISTS doc_summaries(
          doc_id TEXT PRIMARY KEY, source TEXT, company TEXT,
          form TEXT, filing_date TEXT, summary_json TEXT)""")
        con.commit()

def add_message(session_id: str, role: str, content: str):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT INTO conversations VALUES (?,?,?,?)",
                    (session_id, time.time(), role, content))
        con.commit()

def get_history(session_id: str, limit: int = 20):
    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute(
            "SELECT role,content FROM conversations WHERE session_id=? ORDER BY ts DESC LIMIT ?",
            (session_id, limit)).fetchall()
    return list(reversed(rows))

def upsert_doc_summary(doc_id: str, meta: dict):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
        INSERT INTO doc_summaries(doc_id,source,company,form,filing_date,summary_json)
        VALUES(?,?,?,?,?,?)
        ON CONFLICT(doc_id) DO UPDATE SET
          source=excluded.source, company=excluded.company,
          form=excluded.form, filing_date=excluded.filing_date,
          summary_json=excluded.summary_json
        """, (doc_id, meta.get("source",""), meta.get("company",""),
              meta.get("form",""), meta.get("filing_date",""),
              json.dumps(meta.get("summary", {}))))
        con.commit()

def list_doc_summaries():
    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute("""SELECT doc_id,source,company,form,filing_date,summary_json
                              FROM doc_summaries ORDER BY filing_date DESC""").fetchall()
    out = []
    for d,s,c,f,fd,js in rows:
        out.append({"doc_id": d, "source": s, "company": c, "form": f,
                    "filing_date": fd, "summary": json.loads(js)})
    return out
