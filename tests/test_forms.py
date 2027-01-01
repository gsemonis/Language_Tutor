"""Verb forms by person: "who?" tables, who-is-it and change-the-person cards, form mix-ups."""

import json
import random
from pathlib import Path

from langtutor.engine import forms
from langtutor.engine.course import PersonCard, WhoCard, load_course, validate
from langtutor.engine.progress import form_candidates, lesson_stats
from langtutor.engine.session import FORM_PRACTICE, PATTERNS_SEEN, LessonSession
from langtutor.engine.store import Store
from langtutor.tutor.notes import Adjustments, LessonNote
from tests.test_progress import writer_with
from tests.test_session import FakeSTT, FakeVoice, act, right_who


def course_with_cards():
    """The real course, with lesson 11's form cards (vivir) replaced by a few known ones."""
    c = load_course(Path("courses/es-VE"))
    c.lessons[11].who_cards.clear()  # only these, so the tests know what comes when
    c.lessons[11].person_cards.clear()
    c.lessons[11].who_cards += [WhoCard("¿Dónde vives?", "Where do you live?", "vivir", "tu"),
                                WhoCard("Viven en Caracas.", "They live in Caracas.", "vivir", "ellos")]
    c.lessons[11].person_cards += [
        PersonCard("Ask an older man where he lives.", "¿Dónde vive usted?", "vivir", "usted",
                   start="¿dónde vives? (to a friend)", accept=("Señor, ¿dónde vive usted?",))]
    return c


def session(c, store, lesson=11, seed=0):
    s = LessonSession(c, lesson, store, FakeSTT(), FakeVoice(), rng=random.Random(seed))
    s.advance()  # intro
    return s


def until(s, kind):
    while s.current.kind != kind:
        act(s)
    return s.current


def test_tables_mark_what_changes_by_person():
    c = load_course(Path("courses/es-VE"))
    rows = forms.table(c, c.patterns["llamarse"])
    shown = ["".join(f"[{p['text']}]" if p["strong"] else p["text"] for p in r["parts"]) for r in rows]
    assert shown[:3] == ["[me] llam[o]", "[te] llam[as]", "[se] llam[a]"]
    assert [r["who"] for r in rows][:4] == ["I", "you, a friend", "you, polite", "he / she"]
    assert ["".join(f"[{p['text']}]" if p["strong"] else p["text"] for p in r["parts"])
            for r in forms.table(c, c.patterns["ser"])][:2] == ["[soy]", "[eres]"]  # no shared stem


def test_persons_sharing_a_form_share_a_choice():
    c = load_course(Path("courses/es-VE"))
    assert forms.choices(c, c.patterns["ser"]) == [
        ("soy", "I"), ("eres", "you, a friend"), ("es", "you, polite / he / she"), ("somos", "we"),
        ("son", "you all / they")]


def test_forms_are_found_by_spelling_longest_first():
    c = load_course(Path("courses/es-VE"))
    assert forms.forms_in(c, "Ellos se llaman Ana y Luis.") == [("llamarse", "se llaman")]
    assert forms.forms_in(c, "¿Cómo está usted?") == [("estar", "está")]  # not estás: the s is the person
    assert forms.mixup(c, "llamarse", "se llama", ["Me llamo Ana."]) == "me llamo"
    assert forms.mixup(c, "llamarse", "se llama", ["Se llama Ana."]) is None
    assert forms.mixup(c, "vivir", "vive", ["Caracas"]) is None  # no form at all: not a mix-up
    assert forms.item_form(c, "es-de") == ("ser", "es") and forms.item_form(c, "chevere") is None


def test_validate_checks_the_form_in_each_card():
    c = course_with_cards()
    assert validate(c) == []
    c.lessons[11].who_cards.append(WhoCard("Vivo en Caracas.", "", "vivir", "tu"))
    c.lessons[11].person_cards.append(PersonCard("x", "¿Cómo te llamas?", "llamarse", "tu"))  # fine
    c.lessons[7].who_cards.append(WhoCard("Vivo aquí.", "", "vivir", "yo"))  # vivir comes in lesson 11
    problems = validate(c)
    assert len(problems) == 2
    assert any("should have 'vives'" in p for p in problems) and any("isn't introduced" in p for p in problems)


def test_tables_then_hearing_then_saying_before_the_mix_and_tables_shown_once():
    c, store = course_with_cards(), Store(":memory:")
    s = session(c, store)
    kinds = [k for k, _ in s._queue]
    tables = [i for k, i in s._queue if k == "pattern"]
    assert tables == ["estar", "llamarse", "ser", "vivir"]  # every pattern so far, in lesson order
    first_mix = kinds.index("mix")
    assert max(i for i, k in enumerate(kinds) if k == "recall") < kinds.index("pattern")
    assert kinds.index("pattern") < kinds.index("who") < kinds.index("person") < first_mix
    st = until(s, "pattern")
    assert st.phase_title.startswith("Who?") and st.en.startswith("estar") and st.notes
    assert len(st.table) == 7 and len(st.audio) == 7 and st.table[2]["audio"] == 2
    assert s.voice.calls[-5][0] == "usted está"  # each row says who with the form
    s.advance()
    assert json.loads(store.get_setting(PATTERNS_SEEN)) == ["estar"]
    while s.current.kind != "done":
        act(s)
    again = session(c, store)
    assert not any(k == "pattern" for k, _ in again._queue)


def test_who_is_it_a_wrong_pick_names_the_form_and_can_be_undone():
    c, store = course_with_cards(), Store(":memory:")
    s = session(c, store)
    st = until(s, "who")
    assert st.choices == ["I", "you, a friend", "you, polite / he / she", "we", "you all / they"]
    wrong = next(i for i in range(len(st.choices)) if i != right_who(s))
    fb, _ = s.choose(wrong)
    assert fb.verdict == "wrong" and not fb.revealed and "is for" in fb.note
    row = store.db.execute("SELECT * FROM form_log WHERE kind='who'").fetchone()
    assert row["outcome"] == "mixup" and row["kind"] == "who" and row["said"] != row["expected"]
    s.undo()
    assert store.db.execute("SELECT COUNT(*) FROM form_log WHERE kind='who'").fetchone()[0] == 0
    fb, _ = s.choose(right_who(s))
    assert fb.verdict == "correct"
    assert store.db.execute("SELECT outcome FROM form_log WHERE kind='who'").fetchone()[0] == "right"


def test_change_the_person_a_mixup_gets_a_who_hint_then_the_form():
    c, store = course_with_cards(), Store(":memory:")
    s = session(c, store)
    st = until(s, "person")
    assert st.en == "Ask an older man where he lives." and st.task == "¿dónde vives? (to a friend)"
    fb, st2 = s.answer("¿Dónde vives?")
    assert fb.retry and fb.note.startswith("Right verb, wrong person: “vives” is for you, a friend.")
    assert "Who is it about?" in fb.note and "vive”" not in fb.note  # a hint, not the answer
    fb, _ = s.answer("¿Dónde vives?")
    assert fb.revealed and "For you, polite / he / she it's “vive”." in fb.note
    assert store.db.execute("SELECT COUNT(*) FROM form_log WHERE kind='recall'").fetchone()[0] == 4  # vivo, vives...
    rows = store.db.execute("SELECT outcome, said, expected FROM form_log WHERE kind='person'").fetchall()
    assert [tuple(r) for r in rows] == [("mixup", "vives", "vive")]  # the first try only


def test_a_recall_card_with_a_form_logs_the_mixup():
    c, store = course_with_cards(), Store(":memory:")
    s = LessonSession(c, 3, store, FakeSTT(), FakeVoice(), rng=random.Random(0))
    while not (s.current.kind == "recall" and s.current.item_id == "se-llama"):
        act(s)
    fb, _ = s.answer("Me llamo Ana.")
    assert fb.retry and "“me llamo” is for I." in fb.note
    row = store.db.execute("SELECT * FROM form_log WHERE item_id='se-llama'").fetchone()
    assert (row["pattern"], row["outcome"], row["said"]) == ("llamarse", "mixup", "me llamo")


def test_form_numbers_reach_the_note_and_the_note_can_ask_for_more():
    c, store = course_with_cards(), Store(":memory:")
    s = session(c, store)
    until(s, "person")
    s.answer("¿Dónde vives?")
    while s.current.kind != "done":
        act(s)
    stats = lesson_stats(store, c, s.session_id)
    vivir = stats["verb_forms"]["vivir"]
    assert vivir["mixups"] == ["vives for vive"] and vivir["title"].startswith("vivir")
    assert stats["who_is_it_right"].startswith("2 of 2")
    assert form_candidates(stats) == {"vivir": vivir["title"]}
    note = LessonNote(note="n", for_tomorrow="t",
                      adjust=Adjustments(review_first=[], sound_drill=None, form_practice=["vivir", "ser"]))
    writer, messages = writer_with(note)
    out = writer.note(stats, {}, form_candidates(stats))
    assert out.adjust.form_practice == ["vivir"]  # ser wasn't a candidate
    assert "- vivir: vivir" in messages.calls[0]["messages"][0]["content"]
    store.save_note(s.session_id, 11, "{}", out.model_dump_json())
    nxt = session(c, store, lesson=12)
    brought = [i for k, i in nxt._queue if k in ("who", "person")]
    assert 0 < len(brought) <= FORM_PRACTICE and all(i.startswith("11.") for i in brought)


def test_the_possessive_tu_is_not_the_pronoun_tu():
    c = load_course(Path("courses/es-VE"))
    assert forms.forms_in(c, "¿Y tú?", pattern_ids=("mi-tu-su",)) == []
    assert forms.forms_in(c, "Saludos a tu familia.", pattern_ids=("mi-tu-su",)) == [("mi-tu-su", "tu")]


def test_a_spot_target_looks_like_the_other_choices():
    c, store = load_course(Path("courses/es-VE")), Store(":memory:")
    s = session(c, store, lesson=13)
    st = until(s, "speech")
    while st.task != "spot":
        act(s)
        st = s.current
    assert st.en in st.choices and all(" / " not in ch and "..." not in ch for ch in st.choices)
