import json
import os
import sqlite3
from pathlib import Path

_data_dir = Path(os.getenv("DATA_DIR", Path(__file__).parent))
_data_dir.mkdir(parents=True, exist_ok=True)
DB_PATH = _data_dir / "credit_health.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _migrate(conn):
    cols = {row[1] for row in conn.execute("PRAGMA table_info(submissions)").fetchall()}
    if "s3_key" not in cols:
        conn.execute("ALTER TABLE submissions ADD COLUMN s3_key TEXT")
    if "s3_bucket" not in cols:
        conn.execute("ALTER TABLE submissions ADD COLUMN s3_bucket TEXT")
    if "original_filename" not in cols:
        conn.execute("ALTER TABLE submissions ADD COLUMN original_filename TEXT")


def init_db():
    with get_conn() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                bureau TEXT,
                source TEXT NOT NULL,
                report_text TEXT,
                analysis_json TEXT,
                s3_key TEXT,
                s3_bucket TEXT,
                original_filename TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_submissions_phone ON submissions(phone)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_submissions_created ON submissions(created_at DESC)"
        )
        _migrate(conn)
        conn.commit()


def _row_to_dict(row) -> dict:
    d = dict(row)
    if d.get("analysis_json"):
        try:
            d["analysis"] = json.loads(d["analysis_json"])
        except json.JSONDecodeError:
            d["analysis"] = {}
    else:
        d["analysis"] = {}
    return d


def save_submission(
    name,
    phone,
    bureau,
    source,
    report_text,
    analysis_json,
    s3_key=None,
    s3_bucket=None,
    original_filename=None,
):
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO submissions
               (name, phone, bureau, source, report_text, analysis_json,
                s3_key, s3_bucket, original_filename)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                name,
                phone,
                bureau,
                source,
                report_text,
                analysis_json,
                s3_key,
                s3_bucket,
                original_filename,
            ),
        )
        conn.commit()
        return cur.lastrowid


def list_users_summary():
    """One row per phone — latest submission metadata."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT s.id, s.name, s.phone, s.bureau, s.source, s.created_at,
                   s.analysis_json, s.s3_key
            FROM submissions s
            INNER JOIN (
                SELECT phone, MAX(created_at) AS max_created
                FROM submissions
                GROUP BY phone
            ) latest ON s.phone = latest.phone AND s.created_at = latest.max_created
            ORDER BY s.created_at DESC
        """).fetchall()

        counts = {
            r["phone"]: r["cnt"]
            for r in conn.execute(
                "SELECT phone, COUNT(*) AS cnt FROM submissions GROUP BY phone"
            ).fetchall()
        }

    users = []
    for row in rows:
        d = _row_to_dict(row)
        analysis = d.get("analysis") or {}
        users.append({
            "phone": d["phone"],
            "name": d["name"],
            "bureau": d.get("bureau"),
            "submission_count": counts.get(d["phone"], 1),
            "last_submission_at": d["created_at"],
            "latest_submission_id": d["id"],
            "latest_source": d["source"],
            "has_pdf": bool(d.get("s3_key")),
            "verdict": analysis.get("verdict"),
            "roast_title": analysis.get("roast_title"),
            "score": analysis.get("score"),
            "health_rating": analysis.get("health_rating"),
        })
    return users


def list_submissions_by_phone(phone: str):
    phone_digits = "".join(c for c in phone if c.isdigit())
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT * FROM submissions
               WHERE phone = ? OR phone LIKE ?
               ORDER BY created_at DESC""",
            (phone_digits, f"%{phone_digits[-10:]}"),
        ).fetchall()
    return [_submission_summary(_row_to_dict(r)) for r in rows]


def get_submission_detail(submission_id: int):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE id = ?", (submission_id,)
        ).fetchone()
    if not row:
        return None
    d = _row_to_dict(row)
    return _submission_detail(d)


def _submission_summary(d: dict) -> dict:
    analysis = d.get("analysis") or {}
    return {
        "id": d["id"],
        "name": d["name"],
        "phone": d["phone"],
        "bureau": d.get("bureau"),
        "source": d["source"],
        "created_at": d["created_at"],
        "has_pdf": bool(d.get("s3_key")),
        "s3_key": d.get("s3_key"),
        "original_filename": d.get("original_filename"),
        "verdict": analysis.get("verdict"),
        "roast_title": analysis.get("roast_title"),
        "score": analysis.get("score"),
        "health_rating": analysis.get("health_rating"),
    }


def _submission_detail(d: dict) -> dict:
    analysis = d.get("analysis") or {}
    return {
        "id": d["id"],
        "name": d["name"],
        "phone": d["phone"],
        "bureau": d.get("bureau"),
        "source": d["source"],
        "created_at": d["created_at"],
        "report_text": d.get("report_text"),
        "original_filename": d.get("original_filename"),
        "s3_key": d.get("s3_key"),
        "s3_bucket": d.get("s3_bucket"),
        "has_pdf": bool(d.get("s3_key")),
        "analysis": analysis,
        "verdict": analysis.get("verdict"),
        "verdict_emoji": analysis.get("verdict_emoji"),
        "verdict_line": analysis.get("verdict_line"),
        "roast_title": analysis.get("roast_title"),
        "score": analysis.get("score"),
        "health_rating": analysis.get("health_rating"),
        "opening_roast": analysis.get("opening_roast"),
        "roasts": analysis.get("roasts", []),
        "redeeming_quality": analysis.get("redeeming_quality"),
        "redemption_plan": analysis.get("redemption_plan") or analysis.get("action_items", []),
        "share_line": analysis.get("share_line"),
        "score_factors": analysis.get("score_factors"),
    }
