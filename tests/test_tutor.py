import json
import random
from types import SimpleNamespace

import pytest

from langtutor.engine.session import LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.ask import Answer, Example, ask
from langtutor.tutor.llm import LLM, TutorUnavailable
from tests.test_session import COURSE, FakeSTT, FakeVoice, act


class FakeMessages:
    def __init__(self, reply=None, stop_reason="end_turn"):
        self.reply, self.stop_reason, self.calls = reply, stop_reason, []

    def parse(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(
            parsed_output=self.reply, stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=2000, output_tokens=200,
                                  cache_creation_input_tokens=0, cache_read_input_tokens=0),
        )


def fake_llm(store, reply=None, stop_reason="end_turn", budget=2.0):
    messages = FakeMessages(reply or Answer(answer="Because.", examples=[Example(es="hola", en="hi")]), stop_reason)
    return LLM(store, monthly_budget=budget, client=SimpleNamespace(messages=messages)), messages


def session_with_name(lesson=3, name="Sam"):
    store = Store(":memory:")
    store.set_setting("learner_name", name)
    s = LessonSession(COURSE, lesson, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    return s, store


def test_ask_sends_context_and_logs_cost():
    s, store = session_with_name()
    s.advance()
    llm, messages = fake_llm(store)
    a = ask(llm, question="why estás?", context=s.tutor_context(), language="Spanish (Venezuela)",
            instruction="English", dialect="Venezuelan first", session_id=s.session_id)
    assert a.answer == "Because."
    call = messages.calls[0]
    assert call["model"] == "claude-haiku-5-5" and call["output_format"] is Answer
    assert "why estás?" in call["messages"][0]["content"]
    assert "Venezuelan first" in call["system"]
    row = store.db.execute("SELECT kind, input_tokens, output_tokens, cost_usd FROM tutor_log").fetchone()
    assert row["kind"] == "ask" and row["input_tokens"] == 2000
    assert row["cost_usd"] == pytest.approx((2000 * 0.10 + 200 * 0.50) / 1e6)


def test_learner_name_is_not_sent():
    s, store = session_with_name()
    while not (s.current.kind == "turn" and "Sam" in s.current.es):
        act(s)
    assert "Sam" in s.current.es  # shown with the name on screen
    llm, messages = fake_llm(store)
    ctx = s.tutor_context()
    assert "Sam" not in json.dumps(ctx) and "{name}" in json.dumps(ctx)
    ask(llm, question=s._hide_name("how do I say Sam?"), context=ctx, language="Spanish", instruction="English",
        dialect="", session_id=s.session_id)  # the server hides it in the question the same way
    call = messages.calls[0]
    assert "Sam" not in call["system"] + call["messages"][0]["content"]


def test_budget_stops_calls():
    s, store = session_with_name()
    llm, messages = fake_llm(store, budget=0.0)
    with pytest.raises(TutorUnavailable, match="budget"):
        ask(llm, question="?", context=s.tutor_context(), language="Spanish", instruction="English", dialect="")
    assert messages.calls == []


def test_refusal_is_reported_and_logged():
    s, store = session_with_name()
    llm, _ = fake_llm(store, stop_reason="refusal")
    with pytest.raises(TutorUnavailable):
        ask(llm, question="?", context=s.tutor_context(), language="Spanish", instruction="English", dialect="")
    assert store.db.execute("SELECT COUNT(*) FROM tutor_log").fetchone()[0] == 1


def test_context_lists_known_phrases_and_misses():
    s, _ = session_with_name(lesson=1, name="")
    s.advance()
    while s.current.kind != "recall":
        act(s)
    s.skip()  # a miss
    ctx = s.tutor_context()
    assert "hola = hello" in " ".join(ctx["known"]).lower() or any("hola" in k.lower() for k in ctx["known"])
    assert len(ctx["missed"]) == 1


def test_out_of_credits_says_to_add_more():
    import anthropic
    import httpx2 as httpx

    class NoCredits:
        def parse(self, **kw):
            req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            body = {"type": "error", "error": {"type": "invalid_request_error",
                    "message": "Your credit balance is too low to access the Anthropic API."}}
            raise anthropic.BadRequestError(body["error"]["message"],
                                            response=httpx.Response(400, request=req, json=body), body=body)

    s, store = session_with_name()
    llm = LLM(store, monthly_budget=5.0, client=SimpleNamespace(messages=NoCredits()))
    with pytest.raises(TutorUnavailable, match="credits have run out"):
        ask(llm, question="?", context=s.tutor_context(), language="Spanish", instruction="English", dialect="")


def test_default_budget_is_five_dollars(monkeypatch):
    monkeypatch.delenv("LANGTUTOR_LLM_BUDGET", raising=False)
    assert LLM(Store(":memory:")).monthly_budget == 5.0


def test_why_asks_a_fixed_question_with_the_miss_and_logs_it_as_why():
    s, store = session_with_name()
    llm, messages = fake_llm(store)
    ctx = s.tutor_context()
    ctx["feedback"] = {"heard": "Ceveret", "expected": "chévere", "verdict": "wrong",
                       "note": "", "weak": ["“ch” in chévere"]}
    ask(llm, question="ignored", context=ctx, language="Spanish", instruction="English", dialect="", why=True)
    call = messages.calls[0]
    assert "Why?\" tap right after a miss" in call["system"]
    user = call["messages"][0]["content"]
    assert "Why was my answer wrong" in user and "ignored" not in user
    assert "“Ceveret”" in user and "“ch” in chévere" in user
    assert store.db.execute("SELECT kind FROM tutor_log").fetchone()[0] == "why"


def test_context_uses_the_card_on_screen_not_the_next_step():
    s, _ = session_with_name()
    item = COURSE.lessons[3].new_items[0]
    ctx = s.tutor_context({"kind": "mix", "item_id": item.id, "es": "x", "en": "y"})
    assert ctx["step"]["es"] == item.es and ctx["step"]["what"] == "say it from the English"
    other = s.tutor_context({"kind": "fix", "item_id": "fix:0", "es": "Estoy bien", "en": "I'm fine"})
    assert other["step"]["es"] == "Estoy bien"


def test_no_answer_is_described_as_such():
    s, store = session_with_name()
    llm, messages = fake_llm(store)
    ctx = s.tutor_context()
    ctx["feedback"] = {"heard": "", "expected": "chévere", "verdict": "wrong"}
    ask(llm, question="", context=ctx, language="Spanish", instruction="English", dialect="", why=True)
    assert "No answer given" in messages.calls[0]["messages"][0]["content"]
