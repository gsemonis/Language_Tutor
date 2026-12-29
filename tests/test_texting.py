"""The texting exercise (from lesson 8): the lesson's character texts, the learner types,
short forms come in a couple at a time, real mistakes get a "Better:" line."""

import json
import random

from langtutor.engine.progress import lesson_stats
from langtutor.engine.session import FORMS_SEEN, TEXT_FROM_LESSON, LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.texting import TextOpening, TextReply, allowed_forms, forms_in
from tests.test_session import COURSE, FakeSTT, FakeVoice, act

FORMS = [{"short": "jaja", "full": ""}, {"short": "q", "full": "que"}, {"short": "bn", "full": "bien"},
         {"short": "tb", "full": "también"}, {"short": "xq", "full": "porque"}]


class FakeTexter:
    def __init__(self, voice_from=10**6, finish_at=4, better_on=()):
        self.forms, self.voice_from = FORMS, voice_from
        self.finish_at, self.better_on = finish_at, better_on
        self.contexts = []

    def _msg(self, cls, n, **kw):
        return cls(text=f"hola {n} q tal? jaja", full=f"Hola {n}, ¿qué tal?", en=f"hi {n}", better=None, why=None,
                   hint_en="say hi", hint_es="Hola.", finished=n >= self.finish_at, **kw)

    def open(self, ctx, session_id=None):
        self.contexts.append(ctx)
        return self._msg(TextOpening, 0, task_en="Chat with your friend.")

    def reply(self, ctx, messages, session_id=None):
        self.contexts.append(ctx)
        n = sum(1 for m in messages if m["you"])
        r = self._msg(TextReply, n)
        if messages[-1]["text"] in self.better_on:
            r.better, r.why = "Soy de Ohio.", "soy, not es, for yourself"
        return r


def lesson(lid, texter, store=None):
    s = LessonSession(COURSE, lid, store or Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0),
                      texter=texter)
    while s.current.kind not in ("text", "done"):
        act(s)
    return s


def test_texting_comes_last_from_lesson_8_only():
    assert TEXT_FROM_LESSON == 8
    s = LessonSession(COURSE, 8, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0), texter=FakeTexter())
    assert [k for k, _ in s._queue][-1] == "text"
    early = LessonSession(COURSE, 7, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0), texter=FakeTexter())
    assert "text" not in [k for k, _ in early._queue]
    none = LessonSession(COURSE, 8, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert "text" not in [k for k, _ in none._queue]


def test_short_forms_wait_for_their_words_and_come_two_at_a_time():
    assert allowed_forms(FORMS, "hola, ¿qué tal? Muy bien.") == FORMS[:3]  # no también, no porque yet
    assert [f["short"] for f in forms_in("Q tal? jaja, bn bn", FORMS)] == ["q", "jaja", "bn"]
    store = Store(":memory:")
    store.set_setting(FORMS_SEEN, json.dumps(["jaja"]))
    texter = FakeTexter()
    s = lesson(8, texter, store)
    ctx = texter.contexts[0]
    assert [f["short"] for f in ctx["forms_known"]] == ["jaja"]
    assert len(ctx["forms_new"]) == 2 and all(f["short"] != "jaja" for f in ctx["forms_new"])
    first = s.current.lines[0]
    assert {f["short"]: f["new"] for f in first["forms"]} == {"q": True, "jaja": False}
    assert first["full"] == "Hola 0, ¿qué tal?" and first["en"] == "hi 0"


def test_replies_get_a_better_line_only_for_real_mistakes_and_the_chat_ends():
    store = Store(":memory:")
    s = lesson(8, FakeTexter(better_on=("Es de Ohio.",)), store)
    s.text_answer("Es de Ohio.")
    s.text_answer("muy bn, y tu?")
    mine = [ln for ln in s.current.lines if ln["you"]]
    assert mine[0]["better"] == "Soy de Ohio." and mine[0]["why"] and mine[1]["better"] == ""
    assert not s.current.chat["ended"]
    s.text_answer("Chévere.")
    st = s.text_answer("Chao.")  # the character closes at 4
    assert st.chat["ended"] and st.kind == "text"
    done = s.advance()
    assert done.kind == "done" and done.summary["text_replies"] == 4 and done.summary["text_corrected"] == 1
    assert set(json.loads(store.get_setting(FORMS_SEEN))) == {"q", "jaja"}  # the ones actually used
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["texting"]["replies"] == 4 and stats["texting"]["corrections"][0]["better"] == "Soy de Ohio."


def test_a_chat_may_close_after_two_replies_in_unit_2_and_the_limits_reach_the_prompt():
    """Lessons 8-9 ran six replies and padded (2026-12-28): units 1-2 now take 2-4."""
    texter = FakeTexter(finish_at=1)
    s = lesson(8, texter)
    assert (texter.contexts[0]["min_turns"], texter.contexts[0]["max_turns"]) == (2, 4)
    assert s.current.total == 4
    s.text_answer("Soy de Ohio.")
    assert not s.current.chat["ended"]  # a goodbye before the fewest is ignored
    assert s.text_answer("Chao.").chat["ended"]
    from langtutor.tutor.texting import TextPartner
    system = TextPartner(None, language="Spanish", instruction="English", dialect="")._system(texter.contexts[0])
    assert "2 to 4" in system and "usted" in system


def test_the_name_isnt_sent_and_empty_messages_are_refused():
    store = Store(":memory:")
    store.set_setting("learner_name", "Ana")
    texter = FakeTexter()
    s = lesson(8, texter, store)
    s.text_answer("Me llamo Ana.")
    assert s._texting["messages"][1]["text"] == "Me llamo {name}."
    assert s.current.lines[1]["es"] == "Me llamo Ana."
    try:
        s.text_answer("  ")
        raise AssertionError("empty message accepted")
    except ValueError:
        pass


def test_a_voice_note_from_lesson_10_shows_its_text_once_answered():
    s = lesson(10, FakeTexter(voice_from=10))
    assert s.current.lines[0]["voice"] == -1
    s.text_answer("Hola.")
    note = s.current.lines[2]
    assert note["voice"] == 0 and not note["answered"] and len(s.current.audio) == 1
    s.text_answer("Bien.")
    assert s.current.lines[2]["answered"]


def test_texting_resumes():
    store = Store(":memory:")
    s = lesson(8, FakeTexter(), store)
    s.text_answer("Hola.")
    back = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice(), texter=FakeTexter())
    assert back.current.kind == "text" and len(back.current.lines) == 3
