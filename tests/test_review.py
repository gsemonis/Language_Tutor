"""Review lessons (lesson 6 of each unit): recall round, quick listening, situations,
the dialogue with roles swapped, a longer conversation and the can-do check."""

import random

import langtutor.engine.session as session_mod
from langtutor.engine.progress import lesson_stats
from langtutor.engine.session import REVIEW_RECALL, LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.llm import TutorUnavailable
from langtutor.tutor.situation import Fit
from tests.test_chat import FakePartner as ChatOnlyPartner
from tests.test_session import COURSE, FakeSTT, FakeVoice, act


class FakePartner(ChatOnlyPartner):
    llm, language, dialect, instruction = None, "Spanish", "Venezuelan", "English"


def finish_unit(store, wrong=()):
    """Take lessons 1-5, missing the items in `wrong` every time they're asked."""
    for lid in range(1, 6):
        s = LessonSession(COURSE, lid, store, FakeSTT(), FakeVoice(), rng=random.Random(lid))
        while s.current.kind != "done":
            if s.current.item_id in wrong and s.current.kind in ("recall", "mix"):
                s.answer("pizza")
            else:
                act(s)


def review(store, partner=None):
    s = LessonSession(COURSE, 6, store, FakeSTT(), FakeVoice(), rng=random.Random(0), partner=partner)
    s.advance()  # intro
    return s


def drive(s, answer_for=lambda step: step.es):
    while s.current.kind != "done":
        if s.current.kind == "cando":
            s.cando(["yes"] * len(s.current.goals))
        else:
            act(s, answer_for)
    return s.current


def test_review_plan_order_and_weakest_first():
    store = Store(":memory:")
    finish_unit(store, wrong={"chevere", "pana"})
    s = review(store)
    kinds = [k for k, _ in s._queue]
    order = ["mix", "hear", "situation", "speech", "dialogue", "turn", "swap", "cando"]
    seen = [k for k in dict.fromkeys(kinds) if k in order]
    assert seen == order  # no new items; the parts come in this order
    recall = [i for k, i in s._queue if k == "mix"]
    assert len(recall) == REVIEW_RECALL
    assert recall[0] == "chevere"  # missed in four lessons: first
    assert "pana" in recall[:5]  # missed in its one lesson: near the top
    unit = {it.id for lid in range(1, 6) for it in COURSE.lessons[lid].new_items}
    assert {i for k, i in s._queue if k == "hear"} == unit  # every unit item heard
    assert s.current.phase_title == "Recall round"


def test_review_runs_to_the_end_with_summary_and_stats():
    store = Store(":memory:")
    finish_unit(store)
    s = review(store)
    done = drive(s)
    sm = done.summary
    assert sm["situations_total"] == len(COURSE.lessons[6].situations) == sm["situations_ok"]
    assert sm["swap_total"] == sum(1 for ln in COURSE.lessons[6].dialogue if ln.speaker != "B")
    assert set(sm["can_do"]) == set(COURSE.lessons[6].can_do)
    stats = lesson_stats(store, COURSE, s.session_id)
    assert stats["review_lesson"] is True
    assert stats["situations_right"].startswith(f"{sm['situations_ok']} of")
    assert stats["learner_can_do_self_check"] == sm["can_do"]


def test_situation_accepts_listed_answers_and_asks_the_tutor_otherwise(monkeypatch):
    store = Store(":memory:")
    store.set_setting("learner_name", "Sam")
    finish_unit(store)
    calls = []

    def fits(llm, **kw):
        calls.append(kw)
        return Fit(fits="señora" in kw["said"] or "Buenas" in kw["said"], note="Fine for a neighbour.")
    monkeypatch.setattr(session_mod, "situation_fits", fits)
    s = review(store, partner=FakePartner())
    while s.current.kind != "situation":
        act(s)

    # The first scene: morning, an older neighbour. A listed answer: no tutor call.
    fb, nxt = s.answer("Buenos días")
    assert fb.verdict == "correct" and not calls
    # Not listed but fits: the tutor says so, and it counts.
    fb, nxt = s.answer("¡Buenas, señora!")
    assert fb.verdict == "alternative" and fb.note.startswith("That works too.")
    assert calls[-1]["scene"].startswith("Afternoon")
    # Doesn't fit: a retry with the tutor's note, then the answer shown.
    fb, _ = s.answer("Hasta luego, Sam")
    assert fb.retry and fb.note == "Fine for a neighbour."
    assert "Sam" not in calls[-1]["said"] and "{name}" in calls[-1]["said"]  # the name stays here
    fb, _ = s.answer("Hasta luego, Sam")
    assert fb.revealed


def test_situation_without_the_tutor_falls_back_to_the_list(monkeypatch):
    store = Store(":memory:")
    finish_unit(store)

    def down(llm, **kw):
        raise TutorUnavailable("no tutor")
    monkeypatch.setattr(session_mod, "situation_fits", down)
    s = review(store, partner=FakePartner())
    while s.current.kind != "situation":
        act(s)
    fb, _ = s.answer("¡Buenas, señora!")
    assert fb.retry and fb.verdict != "alternative"  # not accepted without the tutor


def test_swap_shows_whose_line_and_checks_it():
    store = Store(":memory:")
    finish_unit(store)
    s = review(store)
    while s.current.kind != "swap":
        act(s)
    line = COURSE.lessons[6].dialogue[int(s.current.item_id.split(":")[1])]
    assert s.current.task == line.speaker != "B"
    fb, _ = s.answer(s.current.es)
    assert fb.verdict == "correct"


def test_review_conversation_is_longer():
    store = Store(":memory:")
    finish_unit(store)
    partner = FakePartner(finish_at=99)
    s = review(store, partner=partner)
    while s.current.kind != "chat":
        if s.current.kind == "cando":
            break
        act(s)
    assert s.current.chat["max_turns"] == session_mod.REVIEW_CHAT_TURNS
    assert partner.calls[0][1]["max_turns"] == session_mod.REVIEW_CHAT_TURNS


def test_cando_needs_every_statement_rated():
    store = Store(":memory:")
    finish_unit(store)
    s = review(store)
    while s.current.kind != "cando":
        act(s)
    n = len(s.current.goals)
    for bad in (["yes"] * (n - 1), ["great"] * n):
        try:
            s.cando(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("bad ratings accepted")
    assert s.cando(["yes", "mostly", "not_yet", "yes", "mostly"][:n]).kind == "done"


def test_spot_offers_unit_phrases_as_choices():
    # Review lessons have no new items: the "which phrase is in it?" choices come from the unit.
    store = Store(":memory:")
    finish_unit(store)
    s = review(store)
    spots = 0
    while s.current.kind != "done":
        st = s.current
        if st.kind == "speech" and st.task == "spot":
            spots += 1
            assert len(st.choices) == session_mod.CHOICES and st.en in st.choices
        if st.kind == "cando":
            s.cando(["yes"] * len(st.goals))
        else:
            act(s)
    assert spots
