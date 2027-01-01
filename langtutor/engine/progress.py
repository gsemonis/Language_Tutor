"""Progress numbers after a lesson, counted by code (no LLM).

The tutor's note (langtutor/tutor/notes.py) is written from these numbers, so it never
has to guess at them. Everything comes from the progress store: the session row and its
saved state (per-step results), the review log (each rated answer) and the tutor log.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langtutor.engine import forms as verb_forms
from langtutor.engine.course import Course
from langtutor.engine.store import Store
from langtutor.recordings import DEFAULT_DIR as RECORDINGS

RATED_PHASES = {"recall": "recall", "mix": "mixed review", "hear": "by ear", "type": "typing", "read": "reading"}
HISTORY = 5  # earlier lessons to compare with
TROUBLE_SESSIONS = 2  # missed in at least this many lessons = keeps coming back


def lesson_stats(store: Store, course: Course, session_id: int) -> dict[str, Any]:
    row = store.db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise KeyError(f"no session {session_id}")
    summary = json.loads(row["summary"] or "{}")
    state = json.loads(row["state"] or "{}")
    results = state.get("results", [])
    reviews = store.db.execute("SELECT * FROM review_log WHERE session_id = ? ORDER BY id", (session_id,)).fetchall()
    lesson = course.lessons.get(row["lesson_id"])

    phases = {}
    for phase, label in RATED_PHASES.items():
        rows = [r for r in reviews if r["phase"] == phase]
        if rows:
            ok = sum(1 for r in rows if _first_try(r))
            phases[label] = {"cards": len(rows), "right_first_try": ok, "percent": round(100 * ok / len(rows))}
    missed = _missed(course, reviews)
    said = [r for r in results if r.get("kind") == "say" and r.get("pron") is not None]
    gaps = sorted(said, key=lambda r: r["pron"] - (r.get("native") or 100))[:3]
    weak_sounds = Counter(s for r in results if r.get("kind") in ("say", "drill") for s in r.get("weak_sounds") or [])
    latencies = sorted(r["latency_ms"] for r in reviews if r["phase"] in ("recall", "mix") and r["latency_ms"])
    tutor = store.db.execute("SELECT kind, request FROM tutor_log WHERE session_id = ?", (session_id,)).fetchall()
    chat = state.get("chat") or {}

    stats = {
        "session_id": session_id,
        "lesson_id": row["lesson_id"],
        "lesson_title": lesson.title if lesson else "",
        "review_lesson": bool(lesson and lesson.review),
        "date": row["started"][:10],
        **_time(store, row),
        "new_items": summary.get("new_items", 0),
        "repeated_after_teacher": _of(summary.get("said_correctly", 0), summary.get("said_total", 0)),
        "right_first_try_by_card_type": phases,
        "missed": missed,
        "keeps_missing": _trouble(store, course, session_id),
        "pronunciation": {
            "average": round(sum(r["pron"] for r in said) / len(said), 1) if said else None,
            "teacher_average": _avg([r.get("native") for r in said]),
            "furthest_from_teacher": [{"es": _es(course, r["item_id"]), "you": r["pron"], "teacher": r.get("native")}
                                      for r in gaps],
            "weak_sounds": dict(weak_sounds.most_common(5)),
        },
        "median_answer_seconds": round(latencies[len(latencies) // 2] / 1000, 1) if latencies else None,
        "natural_speed_lines_right_first_try": _of(summary.get("speech_ok", 0), summary.get("speech_total", 0)),
        "conversation_with_tutor": _conversation(results, summary, chat),
        "asked": sum(1 for t in tutor if t["kind"] == "ask"),
        "why_on": [_why_card(t["request"]) for t in tutor if t["kind"] == "why"],
        "wrong_button_undos": summary.get("undos", 0),
        "earlier_lessons": _history(store, session_id),
        "practice_rounds_since_last_lesson": _practice_since(store, session_id),
    }
    forms = verb_forms.stats(course, store.form_log([session_id]))
    if forms:  # verb forms by person, first tries: who-is-it, change-the-person and recall cards
        stats["verb_forms"] = forms
    if summary.get("who_total"):
        stats["who_is_it_right"] = _of(summary.get("who_ok", 0), summary.get("who_total", 0))
    if summary.get("person_total"):
        stats["change_the_person_right_first_try"] = _of(summary.get("person_ok", 0), summary.get("person_total", 0))
    if summary.get("build_total"):
        stats["own_sentences_right_first_try"] = _of(summary.get("build_ok", 0), summary.get("build_total", 0))
    tries = [r for r in results if r.get("kind") == "word_try"]
    if tries:  # syllable help: as many tries as the learner wants; best and last per piece
        words: dict[str, dict[str, Any]] = {}
        for r in tries:
            p = words.setdefault(r["item_id"], {}).setdefault(r["piece"], {"tries": 0, "best": 0.0, "last": 0.0})
            p["tries"] += 1
            p["best"], p["last"] = max(p["best"], r["pron"]), r["pron"]
        stats["syllable_help"] = [{"word": w, "pieces": [{"piece": k, **v} for k, v in ps.items()]}
                                  for w, ps in words.items()]
    texted = [r for r in results if r.get("kind") == "text"]
    if texted:
        t = texted[-1]
        stats["texting"] = "skipped" if not t.get("replies") else {
            "replies": t["replies"], "needed_correcting": len(t.get("corrected") or []),
            "corrections": [{"wrote": a, "better": b} for a, b in (t.get("corrected") or [])][:3],
            "new_short_forms": t.get("forms_new") or []}
    if summary.get("situations_total") or summary.get("swap_total") or summary.get("can_do"):
        stats["situations_right"] = _of(summary.get("situations_ok", 0), summary.get("situations_total", 0))
        stats["other_speakers_lines_right_first_try"] = _of(summary.get("swap_ok", 0), summary.get("swap_total", 0))
        stats["learner_can_do_self_check"] = summary.get("can_do")  # yes / mostly / not_yet per statement
    return _hide_name(stats, store.get_setting("learner_name"))


def _hide_name(stats: dict[str, Any], name: str | None) -> dict[str, Any]:
    """The learner's name as {name} (answers like "me llamo ..." are quoted), so it isn't sent."""
    if not name:
        return stats
    text = re.sub(rf"\b{re.escape(name)}\b", "{name}", json.dumps(stats, ensure_ascii=False), flags=re.IGNORECASE)
    return json.loads(text)


def unit_stats(store: Store, course: Course, session_id: int) -> list[dict[str, Any]]:
    """Stats for the latest finished session of each lesson in this review lesson's unit."""
    row = store.db.execute("SELECT lesson_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    lesson = course.lessons[row["lesson_id"]]
    out = []
    for lid in [*lesson.review_lessons, lesson.id]:
        last = store.db.execute(
            "SELECT id FROM sessions WHERE lesson_id = ? AND ended IS NOT NULL AND id <= ? ORDER BY id DESC LIMIT 1",
            (lid, session_id)).fetchone()
        if last:
            out.append(lesson_stats(store, course, last["id"]))
    return out


def review_candidates(stats: dict[str, Any]) -> dict[str, str]:
    """Items the note may bring back early: missed today or keeps missing (id -> Spanish)."""
    out = {m["item_id"]: m["es"] for m in stats["keeps_missing"]}
    out.update({m["item_id"]: m["es"] for m in stats["missed"]})
    return out


FORM_WEAK = 80  # a pattern below this percent right (or with any mix-up) may be practised next lesson


def form_candidates(stats: dict[str, Any]) -> dict[str, str]:
    """Patterns the note may ask to practise next lesson: a mix-up today, or under
    FORM_WEAK percent right (id -> title)."""
    out = {}
    for pid, f in (stats.get("verb_forms") or {}).items():
        percent = int(f["right"].rsplit("(", 1)[1].rstrip("%)"))
        if f["mixups"] or percent < FORM_WEAK:
            out[pid] = f["title"]
    return out


def _of(ok: int, total: int) -> str | None:
    """'10 of 14 (71%)', or None when there were none."""
    return f"{ok} of {total} ({round(100 * ok / total)}%)" if total else None


def _conversation(results: list[dict[str, Any]], summary: dict[str, Any], chat: dict[str, Any]) -> str | dict | None:
    """None if the lesson had no conversation (lessons 1-2 by design)."""
    done = [r for r in results if r.get("kind") == "chat"]
    if not done:
        return None
    if not done[-1].get("turns") and done[-1].get("correct") is False:
        return "skipped"
    return {"turns": summary.get("chat_turns", 0),
            "takeaways": [t.get("better", "") for t in chat.get("takeaways", [])]}


def _first_try(r: Any) -> bool:
    return r["rating"] >= 3 and (r["tries"] or 1) <= 1


def _missed(course: Course, reviews: list[Any]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for r in reviews:
        if r["rating"] == 1:
            m = out.setdefault(r["item_id"], {"item_id": r["item_id"], "es": _es(course, r["item_id"]), "how": []})
            m["how"].append(RATED_PHASES.get(r["phase"], r["phase"])
                            + (f": answered “{r['response']}”" if r["response"] and r["response_kind"] == "spoken"
                               and r["verdict"] != "skipped" else ""))
    return list(out.values())


def _trouble(store: Store, course: Course, session_id: int) -> list[dict[str, Any]]:
    rows = store.db.execute(
        "SELECT item_id, COUNT(DISTINCT session_id) AS n FROM review_log WHERE rating = 1 AND session_id <= ? "
        "GROUP BY item_id HAVING n >= ? ORDER BY n DESC", (session_id, TROUBLE_SESSIONS)).fetchall()
    return [{"item_id": r["item_id"], "es": _es(course, r["item_id"]), "lessons_missed": r["n"]}
            for r in rows if r["item_id"] in course.items]


def _history(store: Store, session_id: int) -> list[dict[str, Any]]:
    rows = store.db.execute(
        "SELECT * FROM sessions WHERE id < ? AND ended IS NOT NULL AND lesson_id > 0 ORDER BY id DESC LIMIT ?",
        (session_id, HISTORY)).fetchall()
    out = []
    for row in reversed(rows):
        s = json.loads(row["summary"] or "{}")
        mixed = store.db.execute(
            "SELECT rating, tries FROM review_log WHERE session_id = ? AND phase = 'mix'", (row["id"],)).fetchall()
        out.append({"lesson_id": row["lesson_id"], "date": row["started"][:10],
                    **_time(store, row),
                    "mixed_review_right_first_try": _of(sum(1 for r in mixed if _first_try(r)), len(mixed)),
                    "by_ear_right_first_try": _of(s.get("understood", 0), s.get("heard_total", 0))})
    return out


def _practice_since(store: Store, session_id: int) -> dict[str, Any] | None:
    """Practice rounds (lesson_id 0) finished between the previous lesson and this one."""
    prev = store.db.execute("SELECT MAX(id) FROM sessions WHERE id < ? AND lesson_id > 0", (session_id,)).fetchone()[0]
    rounds = [r["id"] for r in store.db.execute(
        "SELECT id FROM sessions WHERE lesson_id = 0 AND ended IS NOT NULL AND id > ? AND id < ?",
        (prev or 0, session_id))]
    if not rounds:
        return None
    marks = ",".join("?" * len(rounds))
    rows = store.db.execute(f"SELECT rating, tries FROM review_log WHERE session_id IN ({marks})", rounds).fetchall()
    return {"rounds": len(rounds), "cards_right_first_try": _of(sum(1 for r in rows if _first_try(r)), len(rows))}


def _why_card(request: str | None) -> str:
    try:
        return json.loads(request or "{}").get("context", {}).get("step", {}).get("es", "")
    except (ValueError, AttributeError):
        return ""


def _es(course: Course, item_id: str) -> str:
    return course.items[item_id].es if item_id in course.items else item_id


PAUSE_SECONDS = 5 * 60  # of a longer gap between signs of work, only this much counts as work


def _time(store: Store, row: Any, recordings: Path | None = None) -> dict[str, float | None]:
    """Minutes worked, and minutes paused. Clock time alone made interrupted lessons look
    long: lesson 11 ran 72 minutes with a 23-minute gap in it (2026-12-30).

    Signs of work: logged answers, tutor calls and the learner's recordings (one per spoken
    try). Some steps leave none (the intro, listening), so of each gap only the time beyond
    PAUSE_SECONDS counts as paused: an estimate that errs towards a longer lesson."""
    total = _minutes(row["started"], row["ended"])
    if total is None:
        return {"minutes": None, "minutes_paused": None}
    times = [datetime.fromisoformat(t) for (t,) in store.db.execute(
        "SELECT at FROM review_log WHERE session_id = ? UNION ALL SELECT at FROM tutor_log WHERE session_id = ? "
        "UNION ALL SELECT at FROM form_log WHERE session_id = ?", (row["id"], row["id"], row["id"]))]
    folder = recordings or RECORDINGS
    if folder.is_dir():
        times += [datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)
                  for d in folder.glob(f"*-session-{row['id']}") for f in d.iterdir()]
    start, end = datetime.fromisoformat(row["started"]), datetime.fromisoformat(row["ended"])
    marks = sorted([start, end, *(t for t in times if start <= t <= end)])
    paused = sum(max(0.0, (b - a).total_seconds() - PAUSE_SECONDS) for a, b in zip(marks, marks[1:]))
    return {"minutes": round(total - paused / 60, 1), "minutes_paused": round(paused / 60, 1)}


def _minutes(started: str, ended: str | None) -> float | None:
    if not ended:
        return None
    return round((datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds() / 60, 1)


def _avg(values: list[Any]) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None
