import json
import random
from pathlib import Path
from types import SimpleNamespace

from langtutor.engine.progress import lesson_stats, review_candidates
from langtutor.engine.session import LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.llm import LLM
from langtutor.tutor.notes import Adjustments, LessonNote, NoteWriter
from tests.test_session import COURSE, FakeSTT, FakeVoice, fake_pron, run_through
from tests.test_tutor import FakeMessages


def finish(store, lesson, miss=(), pron=None):
    """Run a lesson, saying something wrong for items whose id is in `miss`."""
    s = LessonSession(COURSE, lesson, store, FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0))
    run_through(s, lambda step: "zzz qqq" if step.item_id in miss else step.es)
    return s


def store_with_name(name="Sam"):
    store = Store(":memory:")
    store.set_setting("learner_name", name)
    return store


def test_stats_count_misses_and_first_tries():
    store = store_with_name()
    first = COURSE.lessons[1].new_items[0].id
    s = finish(store, 1, miss={first}, pron=fake_pron)
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["lesson_id"] == 1 and stats["minutes"] is not None
    assert [m["item_id"] for m in stats["missed"]] == [first]
    assert stats["missed"][0]["how"][0].startswith("recall")
    rec = stats["right_first_try_by_card_type"]["recall"]
    assert rec["right_first_try"] < rec["cards"] and rec["percent"] < 100
    assert stats["conversation_with_tutor"] is None  # lesson 1 has none
    assert stats["pronunciation"]["average"] == 80.0
    assert first in review_candidates(stats)


def test_keeps_missing_across_lessons_and_history():
    store = store_with_name()
    item = COURSE.lessons[1].new_items[0].id
    finish(store, 1, miss={item})
    s = finish(store, 1, miss={item})
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["keeps_missing"][0]["item_id"] == item and stats["keeps_missing"][0]["lessons_missed"] == 2
    assert len(stats["earlier_lessons"]) == 1


def test_name_is_hidden_in_stats():
    store = store_with_name("Gabriela")
    lesson = 3
    s = LessonSession(COURSE, lesson, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    # Say the learner's name instead of each answer, so it lands in the review log.
    run_through(s, lambda step: "Gabriela" if step.kind in ("recall", "mix") else step.es)
    text = json.dumps(lesson_stats(store, COURSE, s.session_id), ensure_ascii=False)
    assert "Gabriela" not in text and "{name}" in text


def writer_with(note):
    messages = FakeMessages(note)
    llm = LLM(Store(":memory:"), monthly_budget=5.0, client=SimpleNamespace(messages=messages))
    return NoteWriter(llm, language="Spanish", instruction="English", dialect="", sounds=["r", "rr", "ch"]), messages


def test_note_keeps_only_allowed_changes():
    note = LessonNote(note="Good.", for_tomorrow="The r.",
                      adjust=Adjustments(review_first=["pero", "made-up", "pero"], sound_drill="th"))
    writer, messages = writer_with(note)
    out = writer.note({"session_id": 1}, {"pero": "pero"})
    assert out.adjust.review_first == ["pero"]
    assert out.adjust.sound_drill is None
    user = messages.calls[0]["messages"][0]["content"]
    assert "- pero: pero" in user and "Sound list: r, rr, ch" in user


def save_note(store, session_id, review_first=(), sound=None, for_tomorrow="Watch the r."):
    note = LessonNote(note="n", for_tomorrow=for_tomorrow,
                      adjust=Adjustments(review_first=list(review_first), sound_drill=sound))
    store.save_note(session_id, 1, "{}", note.model_dump_json())


def test_next_lesson_brings_items_back_first_and_drills_the_sound():
    store = store_with_name()
    first = finish(store, 1)
    items = [it.id for it in COURSE.lessons[1].new_items]
    save_note(store, first.session_id, review_first=items[-2:], sound="ch")
    s = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert s.current.kind == "intro"
    assert s.current.summary["for_today"] == "Watch the r."
    queue = s._queue
    mix = [i for k, i in queue if k == "mix"]
    assert mix[:2] == items[-2:]
    drills = [i for k, i in queue if k == "drill"]
    assert drills and queue[1][0] == "drill"
    assert all("ch" in COURSE.items[i].es for i in drills)
    assert s.current.summary["drill"] == "ch"
    # Used once a lesson that applied it is finished.
    assert store.get_note(first.session_id)["applied_in"] == s.session_id
    run_through(s)
    again = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert not any(k == "drill" for k, _ in again._queue)


def test_drill_steps_are_said_and_not_counted_as_new_phrases():
    store = store_with_name()
    first = finish(store, 1)
    save_note(store, first.session_id, sound="ch")
    s = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0), sound_tips={"ch": "Like church."})
    s.advance()
    assert s.current.kind == "drill"
    assert s.current.phase_title == "Sound practice · ch"
    assert "Like church." in s.current.notes
    done = run_through(s)
    assert done.summary["said_total"] == len(COURSE.lessons[2].new_items)
    assert any(r["kind"] == "drill" for r in s.results)


def test_no_note_no_changes():
    store = store_with_name()
    finish(store, 1)
    s = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert s.current.summary is None
    assert not any(k == "drill" for k, _ in s._queue)


def test_a_restarted_lesson_keeps_the_note():
    store = store_with_name()
    first = finish(store, 1)
    save_note(store, first.session_id, for_tomorrow="Watch the r.")
    abandoned = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert abandoned.current.summary["for_today"] == "Watch the r."
    again = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))  # started over
    assert again.current.summary["for_today"] == "Watch the r."
    run_through(again)
    after = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert after.current.summary is None  # used by a finished lesson: not again


def test_interruptions_are_left_out_of_lesson_minutes():
    from langtutor.engine.progress import _time
    store = Store(":memory:")
    store.db.execute("INSERT INTO sessions (id, lesson_id, started, ended) VALUES "
                     "(1, 1, '2026-12-30T10:00:00+00:00', '2026-12-30T10:34:00+00:00')")
    for at in ("10:02", "10:05", "10:25", "10:28", "10:31"):  # 20 minutes away after 10:05
        store.db.execute("INSERT INTO review_log (session_id, item_id, facet, at, rating, phase) "
                         "VALUES (1, 'hola', 'produce', ?, 3, 'recall')", (f"2026-12-30T{at}:00+00:00",))
    row = store.db.execute("SELECT * FROM sessions WHERE id = 1").fetchone()
    # 20 minutes away: the first 5 count as work (some steps leave no trace), 15 as paused
    assert _time(store, row, Path("/nonexistent")) == {"minutes": 19.0, "minutes_paused": 15.0}
