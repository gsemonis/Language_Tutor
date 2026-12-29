"""Lesson 0, sounds and letters (engine/sounds.py)."""
import random

from langtutor.engine.session import LessonSession, TYPED_KINDS
from langtutor.engine.sounds import SOUNDS_LESSON, names, sounds_lesson
from langtutor.engine.store import Store
from tests.test_session import COURSE, FakeSTT, FakeVoice, fake_pron


def start(store=None, pron=None):
    return LessonSession(COURSE, SOUNDS_LESSON, store or Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron,
                         rng=random.Random(0))


def do(s):
    k = s.current.kind
    if k in ("intro", "sound"):
        s.advance()
    elif k in TYPED_KINDS:
        s.type_answer(s.current.es)
    elif k == "build":
        s.answer(s.sounds.lesson.builds[int(s.current.item_id.split(":")[-1])].es)
    else:
        s.answer(s.current.es)


def test_the_course_has_a_lesson_0_built_from_sounds_yaml():
    sl = sounds_lesson(COURSE)
    kinds = [k for k, _ in sl.plan]
    assert kinds.count("sound") == len(COURSE.sounds["sounds"]) + 1  # each sound, then the alphabet
    assert kinds.index("spell") > kinds.index("sound", len(COURSE.sounds["sounds"]))  # names before spelling
    letters = {x["letter"]: x["name"] for x in COURSE.sounds["letters"]}
    assert names("hola", letters) == ["hache", "o", "ele", "a"]
    assert len(letters) == 27 and letters["b"] == "be larga" and letters["v"] == "ve corta"
    for it in sl.items.values():  # not course items: no review cards, not known phrases
        assert it.id not in COURSE.items


def test_lesson_0_runs_through_without_review_cards_or_taking_the_note():
    store = Store(":memory:")
    s = start(store, pron=fake_pron)
    assert s.current.kind == "intro" and s.current.phase_title == "Lesson 0"
    s.advance()
    first = s.current
    assert first.kind == "sound" and first.phase_title.startswith("Sound 1 of") and first.notes
    assert len(first.audio) == len(first.examples) == 3  # the sound alone, then two words
    seen = set()
    while s.current.kind != "done":
        seen.add(s.current.kind)
        if s.current.kind == "say" and s.current.item_id == "sound-0-0":
            assert (s.current.position, s.current.total) == (2, 3)
        if s.current.kind == "spell":
            assert s.current.prompt_audio and s.current.phase_title == "Spelling"
            assert s.voice.calls[-1][0] == ", ".join(names(s.current.es, {x["letter"]: x["name"] for x in COURSE.sounds["letters"]}))
        do(s)
    assert {"sound", "say", "spell", "build"} <= seen
    done = s.current.summary
    assert done["sounds"] and done["shown_as"] == 0 and done["said_total"] > 30
    assert store.db.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 0
    assert store.lesson_status(SOUNDS_LESSON) == "done"
    assert store.pending_note() is None  # lesson 0 never takes the next lesson's note


def test_letter_names_heard_as_letters_count():
    """Speech recognition writes spelled-out names as letters: "A, B, C, D."."""
    s = start()
    while not (s.current.kind == "say" and s.current.item_id == "letters-0"):
        do(s)
    fb, _ = s.answer("A, B, C, D.")
    assert fb.verdict == "correct"


def test_two_word_letter_names_as_recognition_writes_them():
    """Teacher voices, 2026-12-28: "B. Larga", "B. corta", "C. U."."""
    from langtutor.engine.sounds import heard_forms
    assert "a b larga c d" in heard_forms(list("abcd"))
    assert "t u b corta w" in heard_forms(list("tuvw")) and "p c u r s" in heard_forms(list("pqrs"))


def test_a_near_miss_said_well_is_rescued_in_lesson_0():
    """"ye, o" heard as "J. O.": the pronunciation score decides."""
    good = lambda audio, text: (92.0, [{"word": w, "accuracy": 90.0, "error": "None"} for w in text.replace(",", "").split()],
                                [[90.0, 90.0]] * len(text.split()))
    s = start(pron=good)
    while s.current.kind != "build":
        do(s)
    fb, _ = s.answer("J. O.")
    assert fb.verdict == "correct"


def test_a_wrong_spelling_gets_a_second_try_then_the_answer():
    s = start()
    while s.current.kind != "spell":
        do(s)
    fb, step = s.type_answer("ola")
    assert fb.retry and step.kind == "spell" and "hola" not in fb.note and fb.expected == ""
    fb, step = s.type_answer("ola")
    assert fb.revealed and fb.expected == "hola"


def test_lesson_0_resumes():
    store = Store(":memory:")
    s = start(store)
    for _ in range(5):
        do(s)
    again = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert again is not None and again.sounds and again.current.id == s.current.id
