"""Learner progress in SQLite: cards (FSRS state per item facet), review log, sessions.

Single learner (decided 2026-12-01), so there is no learner table. The database lives in
data/ (git-ignored) by default.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB = Path("data/langtutor.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
    item_id     TEXT NOT NULL,
    facet       TEXT NOT NULL,          -- recognize | produce | write | read
    fsrs        TEXT NOT NULL,          -- fsrs.Card.to_dict() as JSON
    due         TEXT NOT NULL,          -- ISO UTC, copied from fsrs for querying
    created_at  TEXT NOT NULL,
    PRIMARY KEY (item_id, facet)
);
CREATE TABLE IF NOT EXISTS review_log (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER,
    item_id     TEXT NOT NULL,
    facet       TEXT NOT NULL,
    at          TEXT NOT NULL,
    rating      INTEGER NOT NULL,       -- fsrs.Rating value: 1 Again, 2 Hard, 3 Good, 4 Easy
    phase       TEXT,
    prompt      TEXT,
    expected    TEXT,
    response    TEXT,
    response_kind TEXT,                 -- spoken | typed
    verdict     TEXT,
    tries       INTEGER,
    hint_used   INTEGER,
    latency_ms  INTEGER,
    pron        TEXT                    -- pronunciation scores JSON, if any
);
CREATE INDEX IF NOT EXISTS review_log_facet ON review_log (facet, at);
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY,
    lesson_id   INTEGER,
    started     TEXT NOT NULL,
    ended       TEXT,
    summary     TEXT,
    state       TEXT                    -- saved LessonSession.state() JSON, for resuming
);
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,       -- e.g. learner_name
    value       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lesson_progress (
    lesson_id    INTEGER PRIMARY KEY,
    status       TEXT NOT NULL,         -- started | done
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS tutor_log (       -- every LLM call: what was asked, what came back, cost
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER,
    at            TEXT NOT NULL,
    kind          TEXT NOT NULL,        -- ask | conversation | note ...
    request       TEXT,                 -- the learner's input (JSON)
    response      TEXT,                 -- the parsed reply (JSON)
    model         TEXT,
    input_tokens  INTEGER,
    output_tokens INTEGER,
    cost_usd      REAL
);
CREATE TABLE IF NOT EXISTS lesson_notes (    -- the tutor's note after a lesson (and report after a review lesson)
    session_id    INTEGER PRIMARY KEY,
    lesson_id     INTEGER,
    at            TEXT NOT NULL,
    stats         TEXT,                 -- the numbers the note was written from (JSON)
    note          TEXT,                 -- LessonNote JSON: note, for_tomorrow, adjust
    report        TEXT,                 -- ReviewReport JSON, review lessons only
    applied_in    INTEGER               -- the session that applied its adjustments
);
CREATE TABLE IF NOT EXISTS form_log (        -- verb forms by person: each first try at a form (engine/forms.py)
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER,
    at          TEXT NOT NULL,
    pattern     TEXT NOT NULL,          -- course pattern id: llamarse, ser...
    expected    TEXT NOT NULL,          -- the form wanted: se llama
    said        TEXT,                   -- another form of the pattern given instead (mixup), or the pick
    outcome     TEXT NOT NULL,          -- right | mixup | other (missed some other way)
    kind        TEXT,                   -- step kind: who | person | mix | recall | type
    item_id     TEXT
);
"""


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


@dataclass
class StoredCard:
    item_id: str
    facet: str
    fsrs: dict[str, Any]
    due: datetime


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: the web server calls in from worker threads, one at a
        # time (it serialises engine calls with a lock).
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(sessions)")}
        if "state" not in cols:
            self.db.execute("ALTER TABLE sessions ADD COLUMN state TEXT")
            self.db.commit()

    # --- verb forms ------------------------------------------------------------------
    def log_form(self, session_id: int | None, pattern: str, expected: str, said: str, outcome: str,
                 kind: str, item_id: str) -> int:
        cur = self.db.execute(
            "INSERT INTO form_log (session_id, at, pattern, expected, said, outcome, kind, item_id) "
            "VALUES (?,?,?,?,?,?,?,?)", (session_id, iso(now_utc()), pattern, expected, said, outcome, kind, item_id))
        self.db.commit()
        return int(cur.lastrowid)

    def delete_form_log(self, log_id: int) -> None:
        self.db.execute("DELETE FROM form_log WHERE id=?", (log_id,))
        self.db.commit()

    def form_log(self, session_ids: list[int]) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(session_ids))
        return list(self.db.execute(f"SELECT * FROM form_log WHERE session_id IN ({marks}) ORDER BY id",
                                    session_ids)) if session_ids else []

    def close(self) -> None:
        self.db.close()

    # --- cards -----------------------------------------------------------------
    def get_card(self, item_id: str, facet: str) -> StoredCard | None:
        row = self.db.execute("SELECT * FROM cards WHERE item_id=? AND facet=?", (item_id, facet)).fetchone()
        return self._card(row) if row else None

    def put_card(self, item_id: str, facet: str, fsrs: dict[str, Any], due: datetime) -> None:
        self.db.execute(
            """INSERT INTO cards (item_id, facet, fsrs, due, created_at) VALUES (?,?,?,?,?)
               ON CONFLICT (item_id, facet) DO UPDATE SET fsrs=excluded.fsrs, due=excluded.due""",
            (item_id, facet, json.dumps(fsrs), iso(due), iso(now_utc())),
        )
        self.db.commit()

    def cards(self, due_before: datetime | None = None) -> Iterator[StoredCard]:
        if due_before is None:
            rows = self.db.execute("SELECT * FROM cards")
        else:
            rows = self.db.execute("SELECT * FROM cards WHERE due <= ?", (iso(due_before),))
        for row in rows:
            yield self._card(row)

    @staticmethod
    def _card(row: sqlite3.Row) -> StoredCard:
        return StoredCard(row["item_id"], row["facet"], json.loads(row["fsrs"]), datetime.fromisoformat(row["due"]))

    # --- review log --------------------------------------------------------------
    def log_review(self, **fields: Any) -> int:
        fields.setdefault("at", iso(now_utc()))
        if isinstance(fields.get("pron"), (dict, list)):
            fields["pron"] = json.dumps(fields["pron"])
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        cur = self.db.execute(f"INSERT INTO review_log ({cols}) VALUES ({marks})", tuple(fields.values()))
        self.db.commit()
        return int(cur.lastrowid)

    def delete_review(self, log_id: int) -> None:
        self.db.execute("DELETE FROM review_log WHERE id=?", (log_id,))
        self.db.commit()

    def log_tutor(self, **fields: Any) -> int:
        fields.setdefault("at", iso(now_utc()))
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        cur = self.db.execute(f"INSERT INTO tutor_log ({cols}) VALUES ({marks})", tuple(fields.values()))
        self.db.commit()
        return int(cur.lastrowid)

    def tutor_cost_since(self, since: datetime) -> float:
        row = self.db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM tutor_log WHERE at >= ?", (iso(since),)).fetchone()
        return float(row[0])

    # --- lesson notes ------------------------------------------------------------
    def save_note(self, session_id: int, lesson_id: int, stats: str, note: str, report: str | None = None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO lesson_notes (session_id, lesson_id, at, stats, note, report) VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, lesson_id, iso(now_utc()), stats, note, report))
        self.db.commit()

    def get_note(self, session_id: int) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM lesson_notes WHERE session_id = ?", (session_id,)).fetchone()

    def pending_note(self) -> sqlite3.Row | None:
        """The note on the most recent finished lesson, unless a finished lesson already applied it."""
        last = self.db.execute(  # lessons only: practice rounds (lesson_id 0) don't take the note
            "SELECT id FROM sessions WHERE ended IS NOT NULL AND lesson_id > 0 ORDER BY id DESC LIMIT 1").fetchone()
        if last is None:
            return None
        # Not used yet, or used by a lesson that was started and then abandoned (restarted).
        return self.db.execute(
            "SELECT n.* FROM lesson_notes n LEFT JOIN sessions s ON s.id = n.applied_in "
            "WHERE n.session_id = ? AND (n.applied_in IS NULL OR s.ended IS NULL)", (last["id"],)).fetchone()

    def mark_note_applied(self, session_id: int, applied_in: int) -> None:
        self.db.execute("UPDATE lesson_notes SET applied_in = ? WHERE session_id = ?", (applied_in, session_id))
        self.db.commit()

    def latency_quantile_ms(self, facet: str, q: float, last_n: int = 200) -> float | None:
        """The answer time (ms) that a share `q` of recent right answers beat."""
        rows = sorted(r[0] for r in self.db.execute(
            """SELECT latency_ms FROM review_log
               WHERE facet=? AND latency_ms IS NOT NULL AND rating > 1
               ORDER BY at DESC LIMIT ?""", (facet, last_n)))
        return rows[min(len(rows) - 1, int(q * len(rows)))] if rows else None

    def first_review_at(self) -> datetime | None:
        row = self.db.execute("SELECT MIN(at) FROM review_log").fetchone()
        return datetime.fromisoformat(row[0]) if row and row[0] else None

    # --- sessions and lesson progress ---------------------------------------------
    def start_session(self, lesson_id: int, track: bool = True) -> int:
        """track=False: not a lesson (a practice round), so no lesson progress."""
        cur = self.db.execute("INSERT INTO sessions (lesson_id, started) VALUES (?, ?)", (lesson_id, iso(now_utc())))
        if track:
            self.db.execute(
                "INSERT INTO lesson_progress (lesson_id, status) VALUES (?, 'started') ON CONFLICT DO NOTHING",
                (lesson_id,),
            )
        self.db.commit()
        return int(cur.lastrowid)

    def end_session(self, session_id: int, summary: str = "") -> None:
        self.db.execute("UPDATE sessions SET ended=?, summary=? WHERE id=?", (iso(now_utc()), summary, session_id))
        self.db.commit()

    def save_session_state(self, session_id: int, state: str) -> None:
        self.db.execute("UPDATE sessions SET state=? WHERE id=?", (state, session_id))
        self.db.commit()

    def session_state(self, session_id: int) -> str | None:
        row = self.db.execute("SELECT state FROM sessions WHERE id=?", (session_id,)).fetchone()
        return row[0] if row else None

    def open_session_id(self, lesson_id: int | None = None) -> int | None:
        """The most recent session that was started but not finished (of one lesson, if
        given), if any. A session is left behind once the same lesson is started again."""
        row = self.db.execute(
            """SELECT id FROM sessions s WHERE ended IS NULL AND state IS NOT NULL
                 AND (? IS NULL OR lesson_id = ?)
                 AND NOT EXISTS (SELECT 1 FROM sessions later
                                 WHERE later.lesson_id = s.lesson_id AND later.id > s.id)
               ORDER BY id DESC LIMIT 1""",
            (lesson_id, lesson_id),
        ).fetchone()
        return int(row[0]) if row else None

    def complete_lesson(self, lesson_id: int) -> None:
        self.db.execute(
            """INSERT INTO lesson_progress (lesson_id, status, completed_at) VALUES (?, 'done', ?)
               ON CONFLICT (lesson_id) DO UPDATE SET status='done', completed_at=excluded.completed_at""",
            (lesson_id, iso(now_utc())),
        )
        self.db.commit()

    def lesson_status(self, lesson_id: int) -> str:
        row = self.db.execute("SELECT status FROM lesson_progress WHERE lesson_id=?", (lesson_id,)).fetchone()
        return row[0] if row else "new"

    # --- settings (learner name, preferences) ---------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.db.commit()
