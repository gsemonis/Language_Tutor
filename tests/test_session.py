import random
from pathlib import Path

from langtutor.engine.course import load_course
from langtutor.engine.session import LessonSession
from langtutor.engine.store import Store
from langtutor.speech.base import Transcript, Word

COURSE = load_course(Path("courses/es-VE"))


class FakeVoice:
    def __init__(self):
        self.calls = []

    def say(self, text, role="teacher", slow=False, variant=0):
        self.calls.append((text, role, variant))
        return Path(f"/fake/{role}-{variant}-{abs(hash(text))}.wav")


class FakeSTT:
    """'Hears' whatever the test put in the audio argument: audio is the spoken text."""

    name = "fake"

    def transcribe(self, audio, language=None, hint=None):
        text = str(audio)
        return Transcript("es", 1.0, text, [Word(0, 0, w, 0.95) for w in text.split()])


def fake_pron(audio, text):
    return (80.0, [{"word": w, "accuracy": 80.0, "error": "None"} for w in text.split()], [[80.0]])


def make(rng_seed=0, pron=None):
    store = Store(":memory:")
    s = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(rng_seed))
    return s, store


def run_through(s, answer_for=lambda step: step.es):
    while s.current.kind != "done":
        if s.current.kind == "listen":
            s.advance()
        else:
            s.answer(answer_for(s.current))
    return s.current


def test_lesson_1_phases_in_order():
    s, _ = make()
    kinds = []
    while s.current.kind != "done":
        kinds.append(s.current.kind)
        if s.current.kind == "listen":
            assert len(s.current.audio) == 3
            s.advance()
        else:
            s.answer(s.current.es)
    n = len(COURSE.lessons[1].new_items)
    assert kinds == ["listen"] * n + ["say"] * n + ["recall"] * n


def test_listen_voices_rotate():
    s, _ = make()
    first = [v for _, _, v in s.voice.calls[:3]]
    s.advance()
    second = [v for _, _, v in s.voice.calls[3:6]]
    assert first[0] == second[0] == 0  # teacher voice first every time
    assert set(first[1:]).isdisjoint(second[1:])


def test_all_correct_completes_lesson_and_schedules():
    s, store = make()
    done = run_through(s)
    assert done.summary["first_try"] == done.summary["recalled"] == len(COURSE.lessons[1].new_items)
    assert store.lesson_status(1) == "done"
    card = store.get_card("hola", "write")
    assert card is not None  # first successful produce unlocks write


def test_wrong_twice_reveals_and_comes_back():
    s, store = make()
    while s.current.kind != "recall":
        s.advance() if s.current.kind == "listen" else s.answer(s.current.es)
    target = s.current.item_id
    fb, nxt = s.answer("pizza")
    assert fb.retry and nxt.item_id == target
    fb, nxt = s.answer("pizza")
    assert fb.revealed and fb.rating == "again" and nxt.item_id != target
    seen_again = False
    while s.current.kind != "done":
        if s.current.item_id == target:
            seen_again = True
        s.answer(s.current.es)
    assert seen_again
    assert s.current.summary["first_try"] == s.current.summary["recalled"] - 1


def test_near_miss_gets_a_hint():
    s, _ = make()
    while not (s.current.kind == "say" and s.current.item_id == "buenas-tardes"):
        s.advance() if s.current.kind == "listen" else s.answer(s.current.es)
    fb, nxt = s.answer("buenos tardes")
    assert fb.verdict == "near_miss" and fb.retry and "buenas" in fb.note


def test_silence_is_not_counted():
    s, _ = make()
    while s.current.kind == "listen":
        s.advance()
    fb, nxt = s.answer("")
    assert fb.verdict == "unclear" and fb.retry and nxt is s.current
    fb, _ = s.answer(s.current.es)
    assert fb.verdict == "correct"


def test_pronunciation_compared_with_native():
    s, _ = make(pron=fake_pron)
    while s.current.kind == "listen":
        s.advance()
    fb, _ = s.answer(s.current.es)
    assert fb.pron.overall == 80.0 and fb.pron.native == 80.0 and fb.pron.close is True


def test_due_cards_from_earlier_lessons_join_recall():
    store = Store(":memory:")
    s1 = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    run_through(s1, answer_for=lambda step: "pizza")  # miss everything: cards due again soon
    from datetime import timedelta
    from langtutor.engine.store import now_utc

    # Pretend a day has passed by pulling due dates back.
    for c in list(store.cards()):
        store.put_card(c.item_id, c.facet, c.fsrs, now_utc() - timedelta(minutes=1))
    s2 = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    recall_items = [i for k, i in s2._queue if k == "recall"]
    assert "hola" in recall_items
