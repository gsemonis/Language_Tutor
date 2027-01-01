"""Practice rounds ("Practice more"): review cards (missed today, due, weakest), a few
make-your-own prompts and a short conversation; no new items, no lesson progress."""

import json
import random

import langtutor.engine.session as session_mod
from langtutor.engine.progress import lesson_stats
from langtutor.engine.session import PRACTICE_LESSON, LessonSession, practice_spec
from langtutor.engine.store import Store
from tests.test_review import FakePartner, drive, finish_unit
from tests.test_session import COURSE, FakeSTT, FakeVoice, act


def take(store, lid, wrong=()):
    s = LessonSession(COURSE, lid, store, FakeSTT(), FakeVoice(), rng=random.Random(lid))
    while s.current.kind != "done":
        if s.current.kind == "cando":
            s.cando(["yes"] * len(s.current.goals))
        elif s.current.item_id in wrong and s.current.kind in ("recall", "mix"):
            s.answer("pizza")
        else:
            act(s)


def practice(store, base, partner=None, seed=0):
    spec = practice_spec(COURSE, base, random.Random(seed))
    return LessonSession(COURSE, base, store, FakeSTT(), FakeVoice(), rng=random.Random(seed),
                         partner=partner, practice=spec)


def test_a_round_reviews_known_cards_then_builds_then_talks():
    store = Store(":memory:")
    finish_unit(store)
    take(store, 6)
    take(store, 7, wrong={"soy-de"})
    s = practice(store, 7, partner=FakePartner())
    kinds = [k for k, _ in s._queue]
    cards = [(k, i) for k, i in s._queue if k in ("mix", "hear", "type", "read")]
    assert 0 < len(cards) <= session_mod.PRACTICE_CARDS
    assert sum(1 for k, _ in cards if k in ("type", "read")) <= session_mod.PRACTICE_TEXT
    assert ("mix", "soy-de") in cards  # missed earlier today
    assert sum(1 for k, _ in cards if k == "hear") >= session_mod.PRACTICE_HEAR  # by ear too
    assert all(COURSE.item(i).lesson_id <= 7 for _, i in cards)
    assert kinds.count("build") == session_mod.PRACTICE_BUILDS and kinds[-1] == "chat"
    assert max(i for i, k in enumerate(kinds) if k in ("mix", "hear", "type", "read")) < kinds.index("build")
    assert not any(k in ("listen", "say", "speech", "dialogue", "turn") for k in kinds)
    g = session_mod.PRACTICE_GOALS
    assert s.current.phase_title == "Practice" and s.current.goals == [g[0], g[1], g[2], g[4]]  # no hard words yet
    early = practice(store, 5)  # unit 1 has no make-your-own, and no tutor here
    assert early.current.goals == [g[0], g[2]]  # but lessons 2-3 have form cards
    assert "who" in [k for k, _ in early._queue]
    store.set_setting(session_mod.PATTERNS_SEEN, "[]")  # tables not seen yet: shown before the cards
    fresh = practice(store, 5, seed=1)
    forms = [k for k, _ in fresh._queue if k in ("pattern", "who", "person")]
    assert forms[0] == "pattern" and "who" in forms
    assert s._chat_max == session_mod.PRACTICE_CHAT_TURNS


def test_a_round_changes_no_lesson_progress_and_keeps_the_note():
    store = Store(":memory:")
    finish_unit(store)
    last = store.db.execute("SELECT MAX(id) FROM sessions").fetchone()[0]
    store.save_note(last, 5, "{}", json.dumps({"for_tomorrow": "x", "adjust": {"review_first": ["hola"]}}))
    s = practice(store, 5)
    assert store.db.execute("SELECT lesson_id FROM sessions WHERE id = ?", (s.session_id,)).fetchone()[0] == PRACTICE_LESSON
    assert store.open_session_id(5) is None and store.open_session_id(PRACTICE_LESSON) == s.session_id
    assert store.pending_note() is not None  # still waiting for the next lesson
    done = drive(s)
    assert done.summary["practice"] and done.summary["new_items"] == 0
    assert store.lesson_status(6) == "new"
    assert store.pending_note() is not None  # a finished round doesn't hide it either
    assert store.db.execute("SELECT COUNT(*) FROM lesson_progress WHERE lesson_id = 0").fetchone()[0] == 0


def test_a_round_resumes_as_a_round():
    store = Store(":memory:")
    finish_unit(store)
    take(store, 6)
    take(store, 7)
    s = practice(store, 7)
    act(s)
    act(s)
    back = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert back.practice_round == s.practice_round and back.lesson.title == "Practice"
    assert [b.en for b in back.lesson.builds] == [b.en for b in s.lesson.builds]
    assert back.current.id == s.current.id


def test_the_next_lesson_note_sees_the_rounds():
    store = Store(":memory:")
    finish_unit(store)
    drive(practice(store, 5))
    drive(practice(store, 5, seed=1))
    s = LessonSession(COURSE, 6, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    drive(s)
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["practice_rounds_since_last_lesson"]["rounds"] == 2
    assert all(h["lesson_id"] > 0 for h in stats["earlier_lessons"])
