"""Syllable help: scored words split into syllables, a weak syllable built up to the
whole word (re, ve·re, ché·ve·re), and hard words in practice rounds."""

import random

import pytest

import langtutor.engine.session as session_mod
from langtutor.engine.session import LessonSession, hard_words, practice_spec
from langtutor.engine.store import Store
from langtutor.profile import load_profile
from langtutor.speech.sounds import segments, syllables
from tests.test_review import finish_unit
from tests.test_session import COURSE, FakeSTT, FakeVoice, act


def split(word):
    segs = segments(word, "es")
    return "·".join("".join(s.letters for s in segs[a:b]) for a, b in syllables(segs, "es"))


@pytest.mark.parametrize("word, expected", [
    ("chévere", "ché·ve·re"), ("siento", "sien·to"), ("llamas", "lla·mas"), ("también", "tam·bién"),
    ("igualmente", "i·gual·men·te"), ("ahora", "a·ho·ra"), ("día", "dí·a"), ("ciudad", "ciu·dad"),
    ("otro", "o·tro"), ("hablar", "ha·blar"), ("perro", "pe·rro"), ("mexicano", "me·xi·ca·no"),
    ("excelente", "ex·ce·len·te"), ("muy", "muy"), ("diecinueve", "die·ci·nue·ve"), ("cuántos", "cuán·tos"),
])
def test_spanish_syllables(word, expected):
    assert split(word) == expected


def scorer(weak_letters=(), single=93.0):
    """Teacher clips score 100 per sound (a lone syllable `single`); the learner's clips
    score 40 on sounds whose letters are in `weak_letters`."""
    def score(audio, text):
        teacher = str(audio).startswith("/fake/")
        out_words, out_sounds = [], []
        for w in text.split():
            segs = segments(w, "es")
            alone = teacher and len(syllables(segs, "es")) == 1 and len(text.split()) == 1
            accs = [single if alone else 100.0 if teacher or s.letters not in weak_letters else 40.0 for s in segs]
            out_words.append({"word": w, "accuracy": min(accs), "error": "None"})
            out_sounds.append(accs)
        return (min(a for s in out_sounds for a in s), out_words, out_sounds)
    return score


def session(pron, lesson=1):
    s = LessonSession(COURSE, lesson, Store(":memory:"), FakeSTT(), FakeVoice(), pron=pron, rng=random.Random(0))
    s.advance()
    return s


def test_scored_words_come_with_their_syllables():
    s = session(scorer(weak_letters=("r",)))
    fb = s._score("learner.wav", session_mod.Target("chévere", (), "chévere"))
    sy = fb.words[0]["syllables"]
    assert [x["text"] for x in sy] == ["ché", "ve", "re"]
    assert [x["weak"] for x in sy] == [False, False, True]


def test_the_build_up_starts_at_the_weak_syllable_and_ends_with_the_word():
    s = session(scorer())
    assert [p["es"] for p in s.word_pieces("chévere", 2)] == ["re", "vere", "chévere"]
    assert [p["es"] for p in s.word_pieces("chévere", 1)] == ["vere", "chévere"]
    assert [p["es"] for p in s.word_pieces("Chévere", 0)] == ["ché", "chévere"]
    long = s.word_pieces("diecinueve", 3)  # die·ci·nue·ve: 4 pieces at most
    assert [p["es"] for p in long] == ["ve", "nueve", "cinueve", "diecinueve"]
    assert len(s.word_pieces("ventiocho", 3)) <= session_mod.WORD_PIECES_MAX
    assert s.word_pieces("tú", 0) == []
    assert all(p["audio"] and p["slow"] for p in long)


def test_a_lone_syllable_is_scored_only_if_the_teacher_scores_well_on_it():
    assert session(scorer(single=93.0)).word_pieces("chévere", 2)[0]["scored"]
    pieces = session(scorer(single=71.0)).word_pieces("chévere", 2)  # like "ve" in the Azure check
    assert not pieces[0]["scored"] and all(p["scored"] for p in pieces[1:])
    assert not any(p["scored"] for p in session(None).word_pieces("chévere", 2))


def test_a_piece_is_scored_against_the_teacher_and_changes_nothing():
    s = session(scorer(weak_letters=("r",)))
    logged = s.store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0]
    fb = s.score_piece("learner.wav", "vere")
    assert fb.native == 100.0 and not fb.close and fb.words[0]["syllables"][1]["weak"]
    assert s.store.db.execute("SELECT COUNT(*) FROM review_log").fetchone()[0] == logged
    s.score_piece("learner.wav", "vere", "chévere")
    tries = [r for r in s.results if r["kind"] == "word_try"]
    assert [(r["item_id"], r["piece"]) for r in tries] == [("vere", "vere"), ("chévere", "vere")]
    from langtutor.engine.progress import lesson_stats
    stats = lesson_stats(s.store, COURSE, s.session_id)
    assert {w["word"] for w in stats["syllable_help"]} == {"vere", "chévere"}
    with pytest.raises(ValueError):
        s.score_piece("learner.wav", "ve re; drop")


def log_try(store, word, weak_letters):
    segs = segments(word, "es")
    sounds = [{"letters": x.letters, "sound": x.sound, "accuracy": 50.0 if x.letters in weak_letters else 95.0,
               "native": 100.0, "weak": x.letters in weak_letters} for x in segs]
    store.log_review(session_id=1, item_id="x", facet="produce", rating=3,
                     pron={"overall": 80, "words": [{"word": word.capitalize() + ".", "accuracy": 80, "sounds": sounds}]})


def test_hard_words_are_weak_in_two_of_their_latest_tries():
    store = Store(":memory:")
    for weak in (("r",), (), ("r",), ()):
        log_try(store, "chévere", weak)
    log_try(store, "siento", ("s",))  # weak once: not yet
    log_try(store, "siento", ())
    for _ in range(3):
        log_try(store, "con", ("n",))  # one syllable: nothing to build up
    log_try(store, "llamas", ("a",))
    log_try(store, "llamas", ("a",))
    assert hard_words(store, "es") == [["llamas", 1, 3], ["chévere", 2, 4]]  # the a of mas, the r of re
    for _ in range(session_mod.HARD_WORD_TRIES):  # better lately: drops out
        log_try(store, "chévere", ())
    assert hard_words(store, "es") == [["llamas", 1, 3]]


def test_practice_rounds_build_up_the_hard_words_before_the_conversation():
    store = Store(":memory:")
    finish_unit(store)
    spec = practice_spec(COURSE, 6, random.Random(0), words=[["chévere", 2]])
    s = LessonSession(COURSE, 6, store, FakeSTT(), FakeVoice(), pron=scorer(), rng=random.Random(0), practice=spec,
                      sound_tips=load_profile("es-VE").pronunciation.get("tips"))
    s.pron = None  # as the server does: answers unscored, the hard words scored
    assert session_mod.PRACTICE_GOALS[3] in s.current.goals
    while s.current.kind != "word":
        act(s)
    st = s.current
    assert st.es == "chévere" and st.phase_title == "Hard words"
    assert [p["es"] for p in st.pieces] == ["re", "vere", "chévere"] and st.pieces[0]["scored"]
    assert "“r” in chévere" in st.notes  # no weak sound stored: the syllable's consonant
    assert "“a” in llamas" in s._word_tip("llamas", 1, 3)
    assert s.score_piece("learner.wav", "vere") is not None
    s.advance()
    assert s.current.kind != "word"
    back = LessonSession.resume(s.session_id, COURSE, store, FakeSTT(), FakeVoice())
    assert back.practice_round["words"] == [["chévere", 2]]
