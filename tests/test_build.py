"""Swap a word (from unit 2): an English prompt, a known frame with one slot changed,
checked by code against the answer and its accepted forms. Not rated, no tutor."""

import random

from langtutor.engine.progress import lesson_stats
from langtutor.engine.session import LessonSession
from langtutor.engine.store import Store
from tests.test_session import COURSE, FakeSTT, FakeVoice, act, fake_pron


def lesson7(store):
    s = LessonSession(COURSE, 7, store, FakeSTT(), FakeVoice(), rng=random.Random(0), pron=fake_pron)
    s.advance()  # intro
    return s


def until_build(s):
    while s.current.kind != "build":
        act(s)
    return s.current


def test_builds_come_before_the_natural_speed_lines():
    s = lesson7(Store(":memory:"))
    kinds = [k for k, _ in s._queue]
    assert kinds.count("build") == len(COURSE.lessons[7].builds) >= 5
    assert kinds.index("build") > max(i for i, k in enumerate(kinds) if k == "mix")
    assert kinds.index("build") < kinds.index("speech")
    st = until_build(s)
    assert st.phase_title == "Make your own" and st.task  # the frame is shown as a hint


def test_any_place_fits_an_open_slot_and_isnt_scored_against_the_example():
    s = lesson7(Store(":memory:"))
    st = until_build(s)
    assert st.es == "Soy de Estados Unidos."
    fb, nxt = s.answer("Soy de Ohio.")
    assert fb.verdict == "correct" and fb.pron is None and nxt.id != st.id
    fb, _ = s.answer("Ella es de Venezuela.")  # the example itself is scored
    assert fb.verdict == "correct" and fb.pron is not None


def test_a_wrong_slot_gets_a_retry_then_the_answer():
    s = lesson7(Store(":memory:"))
    until_build(s)
    s.answer("Soy de Ohio.")
    fb, st = s.answer("Ella es de México.")  # asked for Venezuela
    assert fb.retry and st.kind == "build"
    fb, st = s.answer("Ella es de México.")
    assert fb.revealed and st.kind == "build" and st.es != "Ella es de Venezuela."


def test_builds_count_in_the_summary_and_stats():
    store = Store(":memory:")
    s = lesson7(store)
    while s.current.kind != "done":
        act(s)
    summary = s.current.summary
    assert summary["build_total"] == len(COURSE.lessons[7].builds)
    assert summary["build_ok"] == summary["build_total"]
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["own_sentences_right_first_try"].startswith(f"{summary['build_total']} of")
