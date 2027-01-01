import json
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


def make(rng_seed=0, pron=None, skip_intro=True):
    store = Store(":memory:")
    s = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(rng_seed))
    if skip_intro:
        s.advance()
    return s, store


def act(s, answer_for=lambda step: step.es):
    """Do the current step: next for intro/listen, the right meaning for hear, else speak."""
    if s.current.kind in ("intro", "listen", "dialogue", "word", "pattern"):
        s.advance()
    elif s.current.kind == "text":
        s.skip()
    elif s.current.kind == "who":
        s.choose(right_who(s))
    elif s.current.choices:
        s.choose(s.current.choices.index(s.current.en))
    elif s.current.kind == "type":
        s.type_answer(answer_for(s.current))
    else:
        s.answer(answer_for(s.current))


def right_who(s):
    """The index of the right choice on a who-is-it step."""
    from langtutor.engine.forms import choices
    from langtutor.engine.session import _form_card
    card = _form_card(s.course, "who", s.current.item_id.split(":", 1)[1])
    p = s.course.patterns[card.pattern]
    return [f for f, _ in choices(s.course, p)].index(p.form(card.who))


def run_through(s, answer_for=lambda step: step.es):
    while s.current.kind != "done":
        act(s, answer_for)
    return s.current


def test_lesson_1_phases_in_order():
    s, _ = make(skip_intro=False)
    kinds = []
    while s.current.kind != "done":
        kinds.append(s.current.kind)
        if s.current.kind == "listen":
            assert len(s.current.audio) == 3
        act(s)
    n = len(COURSE.lessons[1].new_items)
    group = ["listen"] * 4 + ["say"] * 4 + ["hear"] * 4 + ["recall"] * 4
    lesson = COURSE.lessons[1]
    turns = sum(1 for ln in lesson.dialogue if ln.speaker == lesson.learner_role)
    extra = ["speech"] * len(lesson.connected_speech) + ["dialogue"] + ["turn"] * turns
    assert kinds == ["intro"] + group * (n // 4) + ["mix"] * n + extra


def test_listen_voices_rotate():
    s, _ = make()
    first = [v for _, _, v in s.voice.calls[-3:]]
    s.advance()
    second = [v for _, _, v in s.voice.calls[-3:]]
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
        act(s)
    target = s.current.item_id
    fb, nxt = s.answer("pizza")
    assert fb.retry and nxt.item_id == target
    fb, nxt = s.answer("pizza")
    assert fb.revealed and fb.rating == "again" and nxt.item_id != target
    seen_again = False
    while s.current.kind != "done":
        if s.current.item_id == target and s.current.kind == "recall":
            seen_again = True
        act(s)
    assert seen_again  # came back within its group's round, before the mixed review
    assert COURSE.item(target).es in s.current.summary["practise_more"]


def test_near_miss_gets_a_hint():
    s, _ = make()
    while not (s.current.kind == "say" and s.current.item_id == "buenas-tardes"):
        act(s)
    fb, nxt = s.answer("buenos tardes")
    assert fb.verdict == "near_miss" and fb.retry and "buenas" in fb.note


def test_a_near_miss_said_right_is_rescued_by_the_score_but_not_a_swapped_sound():
    # "diece ocho" for dieciocho scored 95 (lesson 10): recognition split the word.
    def pron(score, lowest):
        return lambda audio, text: (score, [{"word": w, "accuracy": score, "error": "None"} for w in text.split()],
                                    [[score, lowest]])

    s, _ = make(pron=pron(95.0, 90.0))
    while not (s.current.kind == "say" and s.current.item_id == "buenas-tardes"):
        act(s)
    fb, _ = s.answer("buenos tardes")
    assert fb.verdict == "correct" and "pronunciation score" in fb.note
    s, _ = make(pron=pron(95.0, 0.0))  # the a said as o scores near 0: a real slip
    while not (s.current.kind == "say" and s.current.item_id == "buenas-tardes"):
        act(s)
    fb, _ = s.answer("buenos tardes")
    assert fb.verdict == "near_miss" and fb.retry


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
    recall_items = [i for k, i in s2._queue if k == "mix"]
    assert "hola" in recall_items


def test_practice_after_answer_changes_nothing():
    s, store = make(pron=fake_pron)
    while s.current.kind == "listen":
        s.advance()
    answered = s.current.item_id
    s.answer(s.current.es)
    before = (s.current.id, len(s.results), store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0])
    fb = s.practice(answered, COURSE.item(answered).es)
    assert fb.verdict == "correct" and fb.pron is not None
    fb = s.practice("buenas-tardes", "buenos tardes")
    assert fb.verdict == "near_miss" and "buenas" in fb.note and not fb.retry
    after = (s.current.id, len(s.results), store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0])
    assert before == after


def test_practice_scores_a_misheard_try():
    # "Say it again" goes to the pronunciation score even when recognition got it wrong
    # ("m. m. m. m." for "eme, ene, eñe, o"), and a high score counts it as said.
    def good(audio, text):
        return (95.0, [{"word": w, "accuracy": 95.0, "error": "None"} for w in text.split()], [[95.0]])

    s, _ = make(pron=good)
    fb = s.practice("buenas-tardes", "pizza")
    assert fb.pron is not None and fb.verdict == "correct" and "pronunciation score" in fb.note
    s, _ = make(pron=fake_pron)  # 80: not enough
    fb = s.practice("buenas-tardes", "pizza")
    assert fb.pron is not None and fb.verdict == "wrong"


def test_resume_after_restart_picks_up_the_same_step():
    store = Store(":memory:")
    s = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    while s.current.kind in ("intro", "listen"):
        s.advance()
    s.answer(s.current.es)  # one say step done
    s.answer("pizza")  # wrong once: a retry is pending on this step
    before = (s.current.id, s.current.item_id, s._tries)
    assert store.open_session_id() == s.session_id

    r = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert (r.current.id, r.current.item_id, r._tries) == before
    run_through(r)
    assert r.current.kind == "done" and store.open_session_id() is None
    assert store.lesson_status(1) == "done"


def test_old_database_gets_the_state_column(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, lesson_id INTEGER, started TEXT NOT NULL, ended TEXT, summary TEXT)")
    con.commit()
    con.close()
    store = Store(db)
    assert "state" in {r[1] for r in store.db.execute("PRAGMA table_info(sessions)")}


def test_groups_keep_items_together_and_titles_say_which():
    s, _ = make()
    plan = s._queue
    first_group = [i for k, i in plan[:16]]
    new = [it.id for it in COURSE.lessons[1].new_items]
    assert set(first_group) == set(new[:4])
    assert s.current.phase_title == "Group 1 of 3 · Listen"
    assert (s.current.position, s.current.total) == (1, 4)
    s.advance()
    assert (s.current.position, s.current.total) == (2, 4)
    assert {i for k, i in plan if k == "mix"} == set(new)


def test_both_recalls_are_rated():
    s, store = make()
    run_through(s)
    phases = [r[0] for r in store.db.execute("SELECT phase FROM review_log WHERE item_id='hola' AND facet='produce'")]
    assert sorted(phases) == ["mix", "recall"]


def test_hear_step_hides_text_and_offers_the_meaning():
    s, store = make()
    while s.current.kind != "hear":
        act(s)
    step = s.current
    assert len(step.choices) == 4 and step.en in step.choices and len(set(step.choices)) == 4
    assert not set(step.choices) & {COURSE.item(i).en for i in COURSE.same_meaning(step.item_id)}
    assert step.audio and s.voice.calls[-1][1] == "listening"
    # Same choices, same order, after a restart.
    r = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert r.current.choices == step.choices
    wrong = next(i for i, c in enumerate(step.choices) if c != step.en)
    fb, nxt = s.choose(wrong)
    assert fb.verdict == "wrong" and fb.revealed and fb.rating == "again" and nxt.item_id != step.item_id
    assert store.db.execute("SELECT facet FROM review_log WHERE item_id=?", (step.item_id,)).fetchone()[0] == "recognize"
    assert ("hear", step.item_id) in s._queue  # comes back later


def test_same_meaning_answer_is_also_right_not_a_miss():
    s, store = make()
    while not (s.current.kind == "recall" and s.current.item_id in ("adios", "chao")):
        act(s)
    target = s.current.item_id
    other = COURSE.item("chao" if target == "adios" else "adios").es  # same group: already practised
    fb, nxt = s.answer(other)
    assert fb.verdict == "alternative" and fb.retry and nxt.item_id == target and "Also right" in fb.note
    fb, nxt = s.answer(COURSE.item(target).es)
    assert fb.verdict == "correct" and fb.rating == "hard"  # got it after the hint


def test_same_meaning_twice_shows_the_wanted_one_without_a_miss():
    s, _ = make()
    while not (s.current.kind == "recall" and s.current.item_id == "chao"):
        act(s)
    s.answer("adiós")
    fb, nxt = s.answer("adiós")
    assert fb.verdict == "alternative" and fb.revealed and fb.rating == "hard" and nxt.item_id != "chao"


def test_untaught_same_meaning_word_is_an_ordinary_miss():
    s, _ = make()
    while not (s.current.kind == "recall" and s.current.item_id == "hola"):
        act(s)
    fb, _ = s.answer("buenas")  # buenas is in the second group: not taught yet
    assert fb.verdict == "wrong"


def test_due_reviews_are_capped():
    from datetime import timedelta
    from langtutor.engine import session as session_mod
    from langtutor.engine.store import now_utc

    store = Store(":memory:")
    for lid in (1, 2, 3, 4):
        run_through(LessonSession(COURSE, lid, store, FakeSTT(), FakeVoice(), rng=random.Random(0)))
    for c in list(store.cards()):
        store.put_card(c.item_id, c.facet, c.fsrs, now_utc() - timedelta(minutes=1))
    s5 = LessonSession(COURSE, 5, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    new = {it.id for it in COURSE.lessons[5].new_items}
    older = [(k, i) for k, i in s5._queue if k in ("mix", "hear", "type", "read") and i not in new]
    assert len(older) == session_mod.MAX_DUE
    assert {"mix", "hear", "type"} <= {k for k, _ in older}


def test_chao_heard_as_italian_ciao_counts():
    s, _ = make()
    while not (s.current.kind == "recall" and s.current.item_id == "adios"):
        act(s)
    fb, _ = s.answer("Ciao.")  # how Whisper spelled it in a real lesson
    assert fb.verdict == "alternative"


def test_hearing_the_answer_counts_as_not_remembered():
    s, store = make()
    while s.current.kind != "recall":
        act(s)
    target = s.current.item_id
    s.answer("pizza")
    s.hear_answer()
    fb, nxt = s.answer(COURSE.item(target).es)
    assert fb.verdict == "correct" and fb.rating == "again" and "come back" in fb.note
    assert ("recall", target) in s._queue and nxt.item_id != target


def test_intro_shows_goals_and_sound_tip_and_done_shows_culture():
    s, _ = make(skip_intro=False)
    step = s.current
    assert step.kind == "intro" and step.goals and "vowels" in step.notes
    assert len(step.audio) == len(step.examples) == 5
    done = run_through(s)
    assert "greet" in done.summary["culture_note"]


def _to(s, kind):
    while s.current.kind != kind:
        act(s)
    return s.current


def test_natural_speed_steps():
    s, _ = make()
    step = _to(s, "speech")
    assert step.task == "count_words" and step.es == "Hola, buenos días."
    assert step.en == "3" and "3" in step.choices and len(step.choices) == 4
    fb, nxt = s.choose(step.choices.index("3"))
    assert fb.verdict == "correct" and fb.rating == ""
    assert nxt.task == "repeat"
    s2, _ = make()
    step2 = _to(s2, "speech")
    fb2, _ = s2.choose(next(i for i, c in enumerate(step2.choices) if c != "3"))
    assert fb2.verdict == "wrong" and fb2.note == "It's 3 words." and not fb2.revealed
    fb, nxt = s.answer("Buenas tardes, hasta luego.")
    assert fb.verdict == "correct" and nxt.task == "spot"
    assert "nos vemos" in nxt.choices and not any(c in ("sí", "hasta mañana") for c in nxt.choices if c != "nos vemos")


def test_dialogue_then_turns_with_partner_line_and_model_last():
    s, store = make()
    step = _to(s, "dialogue")
    assert len(step.lines) == len(step.audio) == 4 and [ln["you"] for ln in step.lines] == [False, True, False, True]
    s.advance()
    turn = s.current
    assert turn.kind == "turn" and turn.en == "Hi! Good morning." and turn.lines[0]["es"] == "¡Buenos días!"
    assert len(turn.audio) == 2 and s.voice.calls[-1][1] == "teacher"  # partner line, then the model
    before = store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0]
    s.hear_answer()
    fb, nxt = s.answer("hola buenos días")
    assert fb.verdict == "correct" and nxt.kind == "turn"
    assert store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == before  # not rated
    done = run_through(s)
    assert done.summary["turns_total"] == 2 and done.summary["speech_total"] == 4


def test_name_in_dialogue_with_and_without_a_name():
    store = Store(":memory:")
    s = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    step = _to(s, "turn")
    assert step.es == "Hola, Andrés. Me llamo (your name)." and "(your name)" in step.en
    fb, _ = s.answer("hola andrés me llamo Sam")
    assert fb.verdict == "correct"
    store.set_setting("learner_name", "Sam")
    s2 = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    assert _to(s2, "turn").es == "Hola, Andrés. Me llamo Sam."


def test_dialogue_voices_follow_speaker_gender():
    store = Store(":memory:")
    s = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    a, c = s._speaker_variant("A"), s._speaker_variant("C")
    assert a % 2 == 1 and c % 2 == 0 and a != c  # Andrés a man's voice, Daniela a woman's


def lesson_2_with_typing():
    """Lesson 1 done, every card due: lesson 2's mixed round has typing cards."""
    from datetime import timedelta
    from langtutor.engine.store import now_utc

    store = Store(":memory:")
    run_through(LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), rng=random.Random(0)))
    for c in list(store.cards()):
        store.put_card(c.item_id, c.facet, c.fsrs, now_utc() - timedelta(minutes=1))
    s = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    return s, store


def until(s, kind):
    while s.current.kind != kind:
        assert s.current.kind != "done", f"no {kind} step"
        act(s)


def test_typing_steps_review_write_cards():
    s, store = lesson_2_with_typing()
    assert any(k == "type" for k, _ in s._queue)
    until(s, "type")
    step = s.current
    assert step.en and not step.prompt_audio and not step.choices
    fb, nxt = s.type_answer(step.es)
    assert fb.verdict == "correct" and fb.rating == "good"
    assert store.db.execute("SELECT response_kind FROM review_log WHERE facet='write'").fetchone()[0] == "typed"
    assert store.get_card(step.item_id, "read") is not None  # reading unlocks after typing


def test_typing_ignores_accents_but_shows_them():
    s, _ = lesson_2_with_typing()
    while not (s.current.kind == "type" and s.current.item_id == "adios"):
        if s.current.kind == "done":
            return  # adiós not due in this order; covered by checking tests
        act(s)
    fb, _ = s.type_answer("adios")
    assert fb.verdict == "correct" and "adiós" in fb.note


def test_typing_a_slip_gets_a_second_try_then_the_answer():
    s, _ = lesson_2_with_typing()
    until(s, "type")
    step = s.current
    fb, same = s.type_answer("zzzz qqqq")
    assert fb.retry and same.id == step.id
    fb, _ = s.type_answer("zzzz qqqq")
    assert fb.revealed and fb.rating == "again"


def test_empty_typing_is_not_counted():
    s, _ = lesson_2_with_typing()
    until(s, "type")
    fb, same = s.type_answer("  ")
    assert fb.retry and same.id == s.current.id and s._tries == 0


def test_reading_steps_pick_the_meaning():
    s, store = lesson_2_with_typing()
    run_through(s)
    from datetime import timedelta
    from langtutor.engine.store import now_utc
    for c in list(store.cards()):
        store.put_card(c.item_id, c.facet, c.fsrs, now_utc() - timedelta(minutes=1))
    s3 = LessonSession(COURSE, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    until(s3, "read")
    step = s3.current
    assert step.en in step.choices and not step.prompt_audio
    fb, _ = s3.choose(step.choices.index(step.en))
    assert fb.verdict == "correct"


def test_wrong_button_can_be_undone():
    s, store = make()
    until(s, "hear")
    step = s.current
    card_before = store.get_card(step.item_id, "recognize")
    logs_before = store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0]
    wrong = next(i for i, c in enumerate(step.choices) if c != step.en)
    fb, nxt = s.choose(wrong)
    assert fb.verdict == "wrong" and s.can_undo
    back = s.undo()
    assert back.id == step.id and back.item_id == step.item_id and back.choices == step.choices
    assert store.get_card(step.item_id, "recognize").fsrs == card_before.fsrs
    assert store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == logs_before
    assert not s.can_undo
    fb, _ = s.choose(step.choices.index(step.en))
    assert fb.verdict == "correct"
    assert run_through(s).summary["undos"] == 1


def test_undo_only_right_after_a_wrong_pick():
    import pytest
    s, _ = make()
    until(s, "hear")
    s.choose(s.current.choices.index(s.current.en))
    assert not s.can_undo
    with pytest.raises(ValueError):
        s.undo()


def test_undo_survives_a_restart():
    s, store = make()
    until(s, "hear")
    step = s.current
    s.choose(next(i for i, c in enumerate(step.choices) if c != step.en))
    again = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert again.can_undo and again.undo().item_id == step.item_id


def test_new_typing_cards_are_capped_per_session():
    from langtutor.engine import session as session_mod
    s, store = lesson_2_with_typing()  # lesson 1 unlocked 12 typing cards, none typed yet
    assert sum(1 for k, _ in s._queue if k == "type") == session_mod.MAX_NEW_TEXT["write"]


def test_weak_sounds_are_labelled_with_a_tip():
    """Azure scores each sound without naming it; the engine names them and compares
    with the teacher's score for the same sound."""
    def pron(audio, text):
        if str(audio).startswith("/fake/"):  # the teacher's clip
            return (95.0, [{"word": "Pero", "accuracy": 95.0, "error": "None"}], [[95.0, 95.0, 90.0, 95.0]])
        return (70.0, [{"word": "Pero", "accuracy": 70.0, "error": "None"}], [[95.0, 90.0, 40.0, 95.0]])

    s = LessonSession(COURSE, 2, Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0),
                      sound_tips={"r": "one quick tap"})
    s.advance()
    until(s, "say")
    while not (s.current.kind == "say" and s.current.item_id == "pero"):
        act(s)
    fb, _ = s.answer("pero")
    sounds = fb.pron.words[0]["sounds"]
    assert [x["letters"] for x in sounds] == ["p", "e", "r", "o"]
    assert [x["weak"] for x in sounds] == [False, False, True, False]
    assert sounds[2]["native"] == 90.0
    assert fb.pron.tip == "“r” in pero: one quick tap"


def test_soft_final_s_is_not_flagged():
    def pron(audio, text):
        if str(audio).startswith("/fake/"):
            return (95.0, [{"word": "estás", "accuracy": 95.0, "error": "None"}], [[95.0] * 5])
        return (80.0, [{"word": "estás", "accuracy": 80.0, "error": "None"}], [[95.0, 30.0, 95.0, 95.0, 30.0]])

    s = LessonSession(COURSE, 2, Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0),
                      sound_tips={"s": "like see"})
    s.advance()
    until(s, "say")
    while not (s.current.kind == "say" and s.current.item_id == "como-estas"):
        act(s)
    fb, _ = s.answer(s.current.es)
    weak = [x for w in fb.pron.words for x in w.get("sounds", []) if x["weak"]]
    assert weak == [] and fb.pron.tip == ""


def _misheard_lesson(pron):
    """Lesson 2 up to the recall of chévere, with recognition spelling it "Cevery"."""
    store = Store(":memory:")
    s = LessonSession(COURSE, 2, store, FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0))
    while not (s.current.kind in ("recall", "mix") and s.current.item_id == "chevere"):
        act(s)
    return s


def test_misheard_but_well_pronounced_answer_counts():
    s = _misheard_lesson(lambda audio, text: (95.0, [{"word": "chévere", "accuracy": 92.0, "error": "None"}],
                                              [[100.0, 100.0, 95.0, 80.0, 75.0, 80.0]]))
    fb, _ = s.answer("Cevery")
    assert fb.verdict == "correct" and not fb.retry
    assert "pronunciation score shows you said it" in fb.note
    assert fb.pron is not None


def test_misheard_and_badly_pronounced_answer_still_misses_but_shows_the_sounds():
    s = _misheard_lesson(lambda audio, text: (80.0, [{"word": "chévere", "accuracy": 60.0, "error": "None"}],
                                              [[100.0, 100.0, 95.0, 40.0, 0.0, 10.0]]))
    fb, _ = s.answer("Cevery")
    assert fb.verdict == "wrong" and fb.retry
    assert fb.pron is not None and fb.pron.overall == 80.0


def test_a_missed_answer_keeps_its_score_but_not_for_hard_words():
    """Lesson 8: "es de" missed twice, its scores lost (2026-12-27). A miss keeps its score
    for review, but hard words skip it: the score may be of other words."""
    from langtutor.engine.session import hard_words
    s = _misheard_lesson(lambda audio, text: (80.0, [{"word": "chévere", "accuracy": 60.0, "error": "None"}],
                                              [[100.0, 100.0, 95.0, 40.0, 0.0, 10.0]]))
    fb, _ = s.answer("Cevery")
    while fb.retry:
        fb, _ = s.answer("Cevery")
    row = s.store.db.execute("SELECT verdict, pron FROM review_log WHERE item_id='chevere' ORDER BY id DESC").fetchone()
    assert row[0] == "wrong" and json.loads(row[1])["overall"] == 80.0
    assert hard_words(s.store, "es") == []


def test_a_near_miss_of_another_right_answer_counts_as_also_right():
    """Lesson 8: "todo fino" for ¿todo bien?, heard as "Toro Fino" (2026-12-27)."""
    s = LessonSession(COURSE, 5, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0))
    while not (s.current.kind in ("recall", "mix") and s.current.item_id == "todo-bien"):
        act(s)
    fb, _ = s.answer("Toro Fino.")
    assert fb.verdict == "alternative" and fb.retry and "todo fino" in fb.note


def test_a_misheard_open_phrase_is_scored_without_its_placeholder():
    """Lesson 7: "es de" said well, heard as "Éste" (2026-12-27). es de now has a whole phrase,
    so this uses soy de...: an open phrase is scored as "soy de", without its placeholder."""
    texts = []

    def pron(audio, text):
        texts.append(text)
        return (91.0, [{"word": w, "accuracy": 85.0, "error": "None"} for w in text.split()], [[90.0, 90.0]] * 2)

    s = LessonSession(COURSE, 7, Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0))
    while not (s.current.kind == "say" and s.current.item_id == "soy-de"):
        act(s)
    fb, _ = s.answer("Sólo.")
    assert fb.verdict == "correct" and "soy de" in texts and not any("." in t for t in texts)


def _lesson7_at(item_id, pron):
    s = LessonSession(COURSE, 7, Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0))
    while not (s.current.kind == "say" and s.current.item_id == item_id):
        act(s)
    return s


def test_a_misheard_word_is_rescued_by_its_score_even_when_it_looks_different():
    """Lesson 7: americano heard as "El mexicano"; Azure scored it 88-92 (2026-12-27)."""
    good = lambda audio, text: (91.0, [{"word": "americano", "accuracy": 85.0, "error": "None"}], [[90.0] * 8 + [14.0]])
    fb, _ = _lesson7_at("americano-americana", good).answer("El mexicano.")
    assert fb.verdict == "correct" and "pronunciation score shows" in fb.note


def test_a_swapped_sound_isnt_rescued_even_with_a_high_score():
    """"mexicana" scored as mexicano: 89.8 overall, but the swapped vowel scores 0."""
    swapped = lambda audio, text: (89.8, [{"word": "mexicano", "accuracy": 83.0, "error": "None"}], [[95.0] * 8 + [0.0]])
    fb, _ = _lesson7_at("americano-americana", swapped).answer("El mexicano.")
    assert fb.verdict == "wrong" and fb.pron is not None
    missing = lambda audio, text: (91.0, [{"word": "es", "accuracy": 90.0, "error": "None"},
                                          {"word": "de", "accuracy": 0.0, "error": "Omission"}], [[90.0, 90.0], []])
    fb, _ = _lesson7_at("es-de", missing).answer("Este.")
    assert fb.verdict == "wrong"


def test_position_tips_pick_firm_or_soft():
    """Spanish d, b and g are firm at the start of a word or after certain sounds, soft
    elsewhere; the tip for a weak one says which applies."""
    from langtutor.speech.sounds import segments
    d = {"tip": "general", "hard": "firm d", "soft": "soft d", "hard_after": ["n", "l"]}
    s = LessonSession(COURSE, 2, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0),
                      sound_tips={"d": d, "r": "one quick tap"})
    assert s.sound_tips == {"d": "general", "r": "one quick tap"}  # sound drills use the general tip

    def tip(word, letter_index):
        return s._tip_at(segments(word, "es"), letter_index)

    assert tip("disculpa", 0) == "firm d"  # start of the word
    assert tip("nada", 2) == "soft d"  # between vowels
    assert tip("donde", 3) == "firm d"  # after n
    assert tip("perdón", 3) == "soft d"  # after r
    assert tip("pero", 2) == "one quick tap"  # plain tips are unchanged


def test_slash_cards_read_as_two_words_and_score_the_one_said():
    """'encantado / encantada': the voice shouldn't read the slash ("barra diagonal"), and
    pronunciation is scored against the form the learner said."""
    from langtutor.engine.session import Target, _one_alternative
    s = LessonSession(COURSE, 2, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0))
    item = next(i for les in COURSE.lessons.values() for i in les.new_items if i.id == "encantado-encantada")
    assert s._audio_text(item) == "encantado, encantada"
    t = Target("encantado / encantada", (), "encantado, encantada")
    assert _one_alternative(t, "Encantada.").expected == "encantada"
    assert _one_alternative(t, "encantado").audio_text == "encantado"
    assert _one_alternative(Target("hola", (), "hola"), "ola").expected == "hola"
    # Both transcripts joined, or a word before it: still the form said (lesson 13).
    e = Target("esposo / esposa", (), "esposo, esposa")
    assert _one_alternative(e, "Esposa. Esposa.").expected == "esposa"
    assert _one_alternative(e, "Y esposa. Y esposa.").expected == "esposa"
    assert _one_alternative(e, "esposo esposo").expected == "esposo"


def test_open_session_per_lesson_and_left_behind_when_restarted():
    store = Store(":memory:")
    a = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    a.advance()
    assert store.open_session_id(1) == a.session_id and store.open_session_id(2) is None
    b = LessonSession(COURSE, 1, store, FakeSTT(), FakeVoice(), rng=random.Random(0))  # started over
    b.advance()
    assert store.open_session_id() == b.session_id
    run_through(b)
    assert store.open_session_id() is None  # the abandoned first copy isn't offered again


def test_an_item_with_a_whole_phrase_is_said_as_the_phrase():
    # "es de..." on its own is misheard even in the teacher's voice; say "Ella es de Venezuela."
    s = LessonSession(COURSE, 7, Store(":memory:"), FakeSTT(), FakeVoice(), rng=random.Random(0))
    seen = {}
    while s.current.kind != "done":
        st = s.current
        if st.item_id == "es-de" and st.kind not in seen:
            seen[st.kind] = (st.en, st.es)
            if st.kind == "say":
                fb, _ = s.answer("Es de Venezuela.")  # the fragment, or another place, still counts
                assert fb.verdict == "correct"
                continue
            if st.kind == "recall":
                fb, _ = s.answer("S. D.")  # letters for the fragment
                assert fb.verdict == "correct"
                continue
        act(s)
    assert seen["say"] == ("she's from Venezuela", "Ella es de Venezuela.")
    assert seen["recall"] == ("she's from Venezuela", "Ella es de Venezuela.")
    assert seen["hear"][1] == "es de..."  # hearing and reading keep the fragment


def test_a_score_doesnt_rescue_another_known_word():
    # "trece" heard as "tres" scored 98.8 (lesson 12): the score follows the expected text,
    # so it can't tell two numbers the learner knows apart.
    from langtutor.engine.checking import checker_for
    from langtutor.engine.session import heard_other_item
    chk = checker_for("es-VE")
    assert heard_other_item(COURSE, chk, "trece", ["tres."]) == "tres"
    assert heard_other_item(COURSE, chk, "este-es", ["Esta es."]) == "esta-es"
    assert heard_other_item(COURSE, chk, "chevere", ["Ceveret."]) is None
    assert heard_other_item(COURSE, chk, "es-de", ["Este."]) is None  # not an item on its own
