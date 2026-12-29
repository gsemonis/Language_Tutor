import random

import pytest

from langtutor.engine.session import LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.chat import ChatPartner, Opening, Reply, Slip, Takeaway, WrapUp
from langtutor.tutor.llm import TutorUnavailable
from tests.test_session import COURSE, FakeSTT, FakeVoice, act


def reply(es="¿Y tú?", finished=False, slip=None, cls=Reply, **kw):
    return cls(understood=True, reply_es=es, reply_en="and you?", new_word=None, slip=slip,
               hint_en="Say how you are", hint_es="Bien, gracias", finished=finished, **kw)


class FakePartner:
    def __init__(self, finish_at=5, fail=None):
        self.finish_at, self.fail, self.calls = finish_at, fail, []

    def open(self, ctx, session_id=None):
        self.calls.append(("open", ctx))
        if self.fail == "open":
            raise TutorUnavailable("no tutor")
        return reply("¡Hola, {name}! ¿Cómo estás?", cls=Opening, task_en="Introduce yourself")

    def reply(self, ctx, turns, session_id=None):
        self.calls.append(("reply", ctx, turns))
        if self.fail == "reply":
            raise TutorUnavailable("The tutor is busy. Try again in a moment.")
        n = sum(1 for t in turns if t["you"])
        slip = Slip(said=turns[-1]["es"], better="me llamo {name}", why="Use me llamo.") if n == 1 else None
        return reply("Chao, {name}." if n >= self.finish_at else "¿Y tú?", finished=n >= self.finish_at, slip=slip)

    def wrap_up(self, ctx, turns, slips, session_id=None):
        self.calls.append(("wrap", ctx, turns, slips))
        if self.fail == "wrap":
            raise TutorUnavailable("down")
        return WrapUp(well_done="You kept going.", takeaways=[
            Takeaway(said=s["said"], better=s["better"], en="my name is {name}", why=s["why"]) for s in slips])


def to_chat(partner, lesson=3, name="Sam"):
    store = Store(":memory:")
    store.set_setting("learner_name", name)
    s = LessonSession(COURSE, lesson, store, FakeSTT(), FakeVoice(), rng=random.Random(0), partner=partner)
    while s.current.kind not in ("chat", "done"):
        act(s)
    return s, store


def test_conversation_comes_after_the_dialogue_from_lesson_3():
    s, _ = to_chat(FakePartner())
    assert s.current.kind == "chat"
    assert s.current.es == "¡Hola, Sam! ¿Cómo estás?"  # name filled in locally
    assert s.current.chat["task"] == "Introduce yourself"
    assert s.current.chat["hint_es"] == "Bien, gracias"
    assert s.current.audio
    early, _ = to_chat(FakePartner(), lesson=2)
    assert early.current.kind == "done"
    without, _ = to_chat(None)
    assert without.current.kind == "done"


def test_a_conversation_then_takeaways_to_say():
    partner = FakePartner(finish_at=4)
    s, store = to_chat(partner)
    s.chat_answer("soy Sam")  # gets a slip
    for line in ("bien", "gracias", "chao"):
        assert not s.current.chat["ended"]
        s.chat_answer(line)
    assert s.current.chat["ended"]
    assert s.current.es == "Chao, Sam."
    s.advance()  # wrap-up
    assert s.current.kind == "fix"
    assert s.current.es == "me llamo Sam"
    assert s.current.chat["said"] == "soy Sam"
    assert s.current.chat["well_done"] == "You kept going."
    fb, _ = s.answer("me llamo Sam")
    assert fb.verdict == "correct"
    assert s.current.kind == "done"
    summary = s.current.summary
    assert summary["chat_turns"] == 4
    assert summary["fix_ok"] == 1 and summary["fix_total"] == 1
    assert summary["well_done"] == "You kept going."


def test_name_is_never_sent():
    partner = FakePartner()
    s, _ = to_chat(partner, name="Gabriela")
    s.chat_answer("me llamo Gabriela")
    sent = repr(partner.calls)
    assert "Gabriela" not in sent
    assert "me llamo {name}" in sent


def test_conversation_stops_at_max_turns_even_if_not_finished():
    s, _ = to_chat(FakePartner(finish_at=99))
    most = s.current.chat["max_turns"]
    for _ in range(most - 1):
        s.chat_answer("bien")
    assert not s.current.chat["ended"]
    s.chat_answer("bien")
    assert s.current.chat["ended"]
    with pytest.raises(ValueError):
        s.chat_answer("más")


def test_conversation_and_texting_lengths_grow_with_the_unit():
    """Units 1-2: 3-6 spoken turns, 2-4 texts (2026-12-28); then one more each unit."""
    from langtutor.engine.session import turn_limits, CHAT_TURNS_START, TEXT_TURNS_START
    assert [turn_limits(u, CHAT_TURNS_START, 10) for u in (1, 2, 3, 4)] == [(3, 6), (3, 6), (4, 7), (5, 8)]
    assert [turn_limits(u, TEXT_TURNS_START, 8) for u in (2, 3, 9)] == [(2, 4), (3, 5), (6, 8)]
    s, _ = to_chat(FakePartner(finish_at=99))
    assert s.current.chat["max_turns"] == 6


def test_early_goodbye_is_ignored_before_min_turns():
    s, _ = to_chat(FakePartner(finish_at=1))
    s.chat_answer("hola")
    assert not s.current.chat["ended"]


def test_silence_asks_again_without_calling_the_tutor():
    partner = FakePartner()
    s, _ = to_chat(partner)
    step_id = s.current.id
    fb, step = s.chat_answer("")
    assert fb.retry and step.id == step_id
    assert [c[0] for c in partner.calls] == ["open"]


def test_redo_takes_back_the_last_line():
    s, _ = to_chat(FakePartner())
    s.chat_answer("pedro")
    assert len(s.current.lines) == 3
    s.chat_redo()
    assert len(s.current.lines) == 1
    with pytest.raises(ValueError):
        s.chat_redo()  # the opening stays


def test_tutor_down_mid_conversation_lets_you_retry():
    partner = FakePartner()
    s, _ = to_chat(partner)
    partner.fail = "reply"
    fb, step = s.chat_answer("bien")
    assert fb.retry and "busy" in fb.note
    assert len(step.lines) == 1


def test_tutor_down_at_the_start_skips_the_conversation():
    s, _ = to_chat(FakePartner(fail="open"))
    assert s.current.kind == "done"


def test_wrap_up_failure_falls_back_on_noted_slips():
    partner = FakePartner(finish_at=4)
    s, _ = to_chat(partner)
    for line in ("soy Sam", "bien", "gracias", "chao"):
        s.chat_answer(line)
    partner.fail = "wrap"
    s.advance()
    assert s.current.kind == "fix" and s.current.es == "me llamo Sam"


def test_conversation_resumes_after_restart():
    partner = FakePartner()
    s, store = to_chat(partner)
    s.chat_answer("bien")
    again = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice(), partner=partner)
    assert again.current.kind == "chat" and len(again.current.lines) == 3
    assert [c[0] for c in partner.calls].count("open") == 1


def test_partner_prompt_uses_known_phrases_and_turn_count():
    from tests.test_tutor import FakeMessages
    from types import SimpleNamespace
    from langtutor.tutor.llm import LLM

    messages = FakeMessages(reply())
    llm = LLM(Store(":memory:"), monthly_budget=5.0, client=SimpleNamespace(messages=messages))
    partner = ChatPartner(llm, language="Spanish", instruction="English", dialect="Venezuelan.")
    ctx = {"lesson_id": 3, "lesson_title": "t", "goals": ["Ask a name"], "setting": "A party.",
           "character": "Andrés", "gender": "male", "known": ["hola = hi"]}
    partner.reply(ctx, [{"you": False, "es": "¡Hola!"}] + [{"you": True, "es": "hola"}] * 6)
    call = messages.calls[0]
    assert "Andrés (a man)" in call["system"] and "Venezuelan." in call["system"]
    user = call["messages"][0]["content"]
    assert "- hola = hi" in user and "learner turn 6 of at most 8" in user and "close" in user


def test_a_slip_is_noted_once():
    class Repeats(FakePartner):
        def reply(self, ctx, turns, session_id=None):
            return reply(slip=Slip(said="soy bien", better="estoy bien", why="estar"))

    s, _ = to_chat(Repeats())
    s.chat_answer("soy bien")
    s.chat_answer("sí")
    slips = [t["slip"] for t in s._chat["turns"] if t.get("slip")]
    assert slips == [{"said": "soy bien", "better": "estoy bien", "why": "estar"}]


def test_learner_gender_reaches_the_prompts():
    from tests.test_tutor import FakeMessages
    from types import SimpleNamespace
    from langtutor.tutor.llm import LLM

    messages = FakeMessages(reply())
    llm = LLM(Store(":memory:"), monthly_budget=5.0, client=SimpleNamespace(messages=messages))
    partner = ChatPartner(llm, language="Spanish", instruction="English", dialect="")
    ctx = {"lesson_id": 3, "lesson_title": "t", "goals": [], "setting": "A party.", "character": "Andrés",
           "gender": "male", "known": []}
    partner.reply({**ctx, "learner_gender": "male"}, [{"you": True, "es": "hola"}])
    partner.reply({**ctx, "learner_gender": ""}, [{"you": True, "es": "hola"}])
    assert "The learner is a man" in messages.calls[0]["system"]
    assert "encantado, este es {name}" in messages.calls[0]["system"]
    assert "don't know the learner's gender" in messages.calls[1]["system"]


def test_session_sends_the_saved_gender():
    partner = FakePartner()
    store = Store(":memory:")
    store.set_setting("learner_name", "Sam")
    store.set_setting("learner_gender", "female")
    s = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0), partner=partner)
    while s.current.kind != "chat":
        act(s)
    assert partner.calls[0][1]["learner_gender"] == "female"
