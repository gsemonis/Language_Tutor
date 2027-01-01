"""One lesson, run as a sequence of steps.

The session hands the UI one step at a time; the UI shows it and sends back either
"next" (listen steps) or a spoken answer. Phases in this first version:

New items are taught in small groups (GROUP_SIZE), then everything is mixed:

  intro    title, goals and the lesson's sound tip with example words to hear, and the
           last lesson's "for today" from the tutor's note
  drill    if the last lesson's note asked for it: 2-3 known phrases with a weak sound,
           heard and repeated (like say; not rated)
  for each group of ~4 new items:
    listen   each item played in three rotating voices, with text and meaning
    say      hear the teacher, repeat; checked and pronunciation-scored (not rated)
    hear     audio only in a new voice, no text: pick the meaning (recognize facet)
    recall   English shown, say the Spanish (produce facet, FSRS-rated)
  mix      all of today's items shuffled, plus due cards from earlier lessons
           (produce as recall, recognize as hear), at most MAX_DUE of them, most
           at risk first (FSRS-rated again: the second, harder retrieval)
  speech   natural-speed lines in rotating voices: count the words, pick the phrase
           heard, or say it back (not rated)
  dialogue the lesson's conversation: heard first without text, then with it
  turn     the learner's lines in the conversation: hear the other speaker, see the
           English, say the Spanish (checked, not rated)
  chat     from lesson 3, a short spoken conversation with a character from the
           lesson's setting (LLM, see langtutor/tutor/chat.py); no corrections during it
  fix      the conversation's 2-3 takeaways: see the better version, hear it, say it
           (checked and scored, not rated)
  done     summary and the lesson's culture note; lesson marked complete

In recall, an answer that means nearly the same (chao for "goodbye", see `same_as` in
the lesson files) is "also right": not a miss, and the learner is asked for the other one.

Small groups keep new material within working memory and put the first recall a
minute or two after learning; the mixed round spaces a second recall and makes
look-alikes (buenos días / buenas tardes) compete. A missed recall comes back later
in the session until it is recalled once (successive relearning).

The LLM tutor is passed in like the speech engines (the conversation partner); the
engine decides the steps and calls it only for the conversation.

Speech engines are passed in, so tests run with fakes and no GPU or network.
"""

from __future__ import annotations

import difflib
import json
import logging
import random
import re
import time
from datetime import datetime
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Protocol

from langtutor.engine import forms as verb_forms
from langtutor.engine.checking import CheckResult, Verdict, checker_for
from langtutor.engine.course import Course, Item, Lesson, personalise
from langtutor.engine.listening import hear_and_check
from langtutor.engine.rating import PRON_SOUND_GAP, Attempt, pron_close_to_native
from langtutor.engine.scheduler import ReviewScheduler
from langtutor.engine.store import Store, iso
from langtutor.speech.base import Audio, SpeechToText
from langtutor.speech.sounds import is_vowel, segments, syllables
from langtutor.tutor.chat import MAX_TURNS as CHAT_MAX_TURNS, MIN_TURNS as CHAT_MIN_TURNS
from langtutor.tutor.llm import TutorUnavailable
from langtutor.tutor.texting import NEW_FORMS, allowed_forms, forms_in
from langtutor.engine.sounds import SOUNDS_LESSON, SHOWN_AS, sounds_lesson
from langtutor.tutor.situation import situation_fits

log = logging.getLogger(__name__)

LISTEN_VOICES = 3  # each new item heard in this many voices
GROUP_SIZE = 4  # new items taught together before moving on
RECALL_KINDS = ("recall", "mix")  # English shown, say the Spanish (produce facet)
WHOLE_KINDS = ("say", *RECALL_KINDS)  # said steps that use an item's whole phrase, if it has one
PRODUCE_KINDS = (*RECALL_KINDS, "type")  # English shown, give the Spanish (said or typed)
CHOICE_KINDS = ("hear", "read")  # rated steps answered by picking a meaning
RATED_KINDS = (*PRODUCE_KINDS, *CHOICE_KINDS)  # steps rated with FSRS
FACET_OF = {"recall": "produce", "mix": "produce", "hear": "recognize", "type": "write", "read": "read"}
KIND_OF_FACET = {"produce": "mix", "recognize": "hear", "write": "type", "read": "read"}  # due card -> review step
EXTRA_KINDS = ("speech", "dialogue", "turn", "chat", "fix", "situation", "swap", "cando", "build", "word",
               "text", "sound", "pattern", "who", "person")  # not rated
SPOKEN_KINDS = ("say", "drill", *RECALL_KINDS, "speech", "turn", "fix", "situation", "swap", "build",
                "person")  # answered by speaking
LINE_KINDS = ("turn", "swap", "situation", "build", "person")  # say a line that fits: checked, logged, not rated
# Forms by person (engine/forms.py): a "who?" table the first time a pattern comes up, then
# who-is-it cards (hear it, pick who it's about) and change-the-person cards (say it for
# someone else). Not FSRS cards: every first try is logged in form_log instead.
PATTERNS_SEEN = "patterns_seen"  # setting: pattern ids whose table was shown (JSON list)
FORM_PRACTICE = 4  # earlier who / person cards added when the last note asks for a pattern
PRACTICE_FORMS = 6  # who / person cards in a practice round (forms were the main trouble after unit 2)
REVIEW_RECALL = 30  # review lessons: the unit's weakest items recalled, worst first
REVIEW_TEXT = 8  # review lessons: due typing / reading cards
REVIEW_CHAT_TURNS = CHAT_MAX_TURNS  # review lessons: 12 turns ran out of things to say in unit 1 (lesson 6)
# Conversation and texting length, (fewest, most) learner turns, grow with the unit: in units
# 1-2, 4-8 spoken turns and 4-6 texts were more than the known phrases could fill (lessons
# 8-9: the character repeated itself; 2026-12-28). One more per unit after that, up to a cap.
CHAT_TURNS_START = (3, 6)
TEXT_TURNS_START = (2, 4)
TURNS_GROW_FROM_UNIT = 3
CHAT_TURNS_CAP = 10
TEXT_TURNS_CAP = 8
CAN_DO_RATINGS = ("yes", "mostly", "not_yet")
DRILL_ITEMS = 3  # phrases in a sound drill
CHAT_FROM_LESSON = 3  # earlier lessons have too few phrases for a conversation
TEXT_FROM_LESSON = 8  # the texting exercise (decided 2026-12-27)
FORMS_SEEN = "texting_forms_seen"  # setting: short forms already introduced (JSON list)
CHAT_NAMES = {"female": "Daniela", "male": "Andrés"}  # when the setting names no one
TYPED_KINDS = ("type", "spell")  # steps answered by typing (spell: lesson 0, a word spelled out)
CHOICES = 4  # meanings offered in a hear step
MAX_DUE = 45  # due cards from earlier lessons per session (30 until 2026-12-26; the learner is fine with up to an hour)
MAX_NEW_TEXT = {"write": 8, "read": 4}  # typing / reading cards seen for the first time, per session
STATE_VERSION = 2  # saved sessions from older versions aren't resumed

# "Practice more": a short extra round, on demand (docs/engine_design.md).
PRACTICE_LESSON = 0  # sessions.lesson_id of practice rounds (no lesson 0)
PRACTICE_CARDS = 15  # review cards per round: missed today, due, then weakest
PRACTICE_MISSED = 5  # at most this many of them missed earlier today
PRACTICE_TEXT = 4  # typing / reading cards among them
PRACTICE_HEAR = 3  # listening cards among them, kept free for the weakest items
PRACTICE_BUILDS = 3  # make-your-own prompts from recent lessons
PRACTICE_CHAT_TURNS = 6  # at most; never more than the latest lesson's limit
PRACTICE_WORDS = 3  # hard words built up syllable by syllable
PRACTICE_GOALS = ["Review your weakest and due phrases, aloud and by ear",
                  "Make your own sentences", "Who is it? Pick the right form for the person",
                  "Your hard words, syllable by syllable", "A short conversation with the tutor"]

# Syllable help: a word with a weak syllable built up from that syllable to the end
# (re, ve·re, ché·ve·re), the teacher first each time (docs/engine_design.md).
WORD_PIECES_MAX = 4  # pieces in a build-up; longer words skip some in the middle
WORD_SINGLE_MIN = 85.0  # a one-syllable piece is scored only if the teacher's clip scores this
HARD_WORD_TRIES = 6  # a word's latest scored tries looked at for "hard words"
HARD_WORD_WEAK = 2  # ... of which at least this many had a weak syllable


def practice_spec(course: Course, base_id: int, rng: random.Random,
                  words: list[list[Any]] | None = None) -> dict[str, Any]:
    """What a practice round draws on: phrases up to `base_id` (the last lesson finished),
    a few make-your-own prompts, hard words (from hard_words()) and the conversation scene
    of one of the last 3 lessons."""
    recent = [l for l in sorted(course.lessons.values(), key=lambda l: l.id) if l.id <= base_id]
    builds = [(l.id, n) for l in recent for n in range(len(l.builds))]
    rng.shuffle(builds)
    scenes = [l.id for l in recent[-4:] if not l.review and l.dialogue and l.id >= CHAT_FROM_LESSON][-3:]
    cards = [(kind, f"{l.id}.{n}") for l in recent
             for kind, of in (("who", l.who_cards), ("person", l.person_cards)) for n in range(len(of))]
    rng.shuffle(cards)
    return {"base": base_id, "chat": rng.choice(scenes) if scenes else 0,
            "builds": [list(b) for b in builds[:PRACTICE_BUILDS]], "words": list(words or [])[:PRACTICE_WORDS],
            "forms": [list(c) for c in sorted(cards[:PRACTICE_FORMS], key=lambda c: c[0] != "who")]}


def hard_words(store: Store, language: str, limit: int = PRACTICE_WORDS) -> list[list[Any]]:
    """Words of two or more syllables that had a weak syllable in at least HARD_WORD_WEAK of
    their latest HARD_WORD_TRIES scored tries, most often weak first: [[word, syllable, sound],
    ...], with the syllable that was weak most often and its sound that was weak most often."""
    tries: dict[str, list[int | None]] = {}  # word -> per try, the weak syllable (or None)
    weak_sounds: dict[str, list[int]] = {}  # word -> every weak sound, by index
    for (raw,) in store.db.execute(
            "SELECT pron FROM review_log WHERE pron IS NOT NULL AND verdict IS NOT 'wrong' ORDER BY id DESC"):
        try:
            words = json.loads(raw).get("words", [])
        except (ValueError, AttributeError):
            continue
        for w in words:
            word = "".join(c for c in str(w.get("word", "")).lower() if c.isalpha())
            if not word or len(tries.get(word, [])) >= HARD_WORD_TRIES:
                continue
            segs = segments(word, language)
            spans = syllables(segs, language) if segs else None
            sounds = w.get("sounds") or []
            if not spans or len(spans) < 2:
                continue
            weak = None
            if len(sounds) == len(segs):
                gaps = [(sum(1 for x in sounds[a:b] if x.get("weak")), k) for k, (a, b) in enumerate(spans)]
                n, k = max(gaps)
                weak = k if n else None
                weak_sounds.setdefault(word, []).extend(i for i, x in enumerate(sounds) if x.get("weak"))
            tries.setdefault(word, []).append(weak)
    found = []
    for word, ts in tries.items():
        weak = [k for k in ts if k is not None]
        if len(weak) >= HARD_WORD_WEAK:
            most = max(set(weak), key=lambda k: (weak.count(k), k))
            a, b = syllables(segments(word, language), language)[most]
            inside = [i for i in weak_sounds.get(word, []) if a <= i < b]
            sound = max(set(inside), key=inside.count) if inside else a
            found.append((len(weak) / len(ts), len(weak), word, most, sound))
    found.sort(key=lambda f: (-f[0], -f[1], f[2]))
    return [[word, k, sound] for _, _, word, k, sound in found[:limit]]


def practice_lesson(course: Course, spec: dict[str, Any]) -> Lesson:
    """A lesson-shaped round: no new items; known phrases up to the base lesson."""
    base = course.lessons[spec["base"]]
    scene = course.lessons.get(spec.get("chat") or 0)
    return replace(
        base, title="Practice", goals=list(scene.goals) if scene else [], new_items=[], connected_speech=[],
        dialogue_setting=scene.dialogue_setting if scene else "", learner_role=scene.learner_role if scene else "",
        speakers=dict(scene.speakers) if scene else {}, dialogue=list(scene.dialogue) if scene else [],
        conversation=dict(scene.conversation) if scene else {}, review=False, review_lessons=[], situations=[],
        can_do=[], pronunciation_focus="", sound_examples=[], culture_note="",
        builds=[course.lessons[lid].builds[n] for lid, n in spec.get("builds", [])])
NATIVE_SOUND_TYPICAL = 90.0  # a sound's usual score from native speech, when there's no reference
MAX_TRIES = 2  # answers per step before the answer is shown
MAX_RELEARN = 3  # times a missed recall card comes back in one session
RELEARN_GAP = 3  # steps before a missed card comes back
# A spoken answer marked wrong is checked with pronunciation scoring against the answer,
# since speech recognition mishears short or similar words ("Cevery" for chévere,
# "Este" for es de, "El mexicano" for americano). Accepted when the score is at least
# SOUND_ALIKE_OVERALL, every word at least SOUND_ALIKE_WORD with nothing missing, and no
# sound below SOUND_ALIKE_SOUND: a swapped sound scores 0 ("mexicana" scored as mexicano
# gets 89.8 overall). Set from the learner's lesson 7 recordings and wrong words said by
# the teacher voices (2026-12-27): right 88-92, wrong 0-86 or a sound at 0.
SOUND_ALIKE_OVERALL = 88.0
SOUND_ALIKE_WORD = 70.0
SOUND_ALIKE_SOUND = 10.0


def heard_other_item(course: Course, checker: Any, item_id: str | None, heard: list[str]) -> str | None:
    """The id of another course item that speech recognition heard exactly ("tres" for trece,
    "esta es" for este es), or None. The pronunciation score is steered by the expected
    text, so it can score a different known word highly: then it mustn't rescue the answer."""
    keys = {checker.sound_key(checker.normalise(h)) for h in heard if h}
    for other_id, other in course.items.items():
        if other_id == item_id:
            continue
        for form in other.es.split(" / "):
            if checker.sound_key(checker.normalise(form.replace("...", "").replace("…", ""))) in keys:
                return other_id
    return None


def _sounds_alike(pron: "PronScore | None") -> bool:
    """The pronunciation score shows the expected words were said, whatever recognition wrote."""
    return bool(pron) and pron.overall >= SOUND_ALIKE_OVERALL and all(
        w["accuracy"] >= SOUND_ALIKE_WORD and w.get("error", "None") == "None" for w in pron.words) \
        and (pron.lowest is None or pron.lowest >= SOUND_ALIKE_SOUND)


class Voice(Protocol):
    def say(self, text: str, role: str = "teacher", slow: bool = False, variant: int = 0) -> Path: ...


@dataclass
class PronScore:
    overall: float  # learner's pronunciation score, 0-100
    native: float | None  # same text spoken by the teacher voice, for comparison
    close: bool | None  # close enough to native (feeds Easy, later)
    words: list[dict[str, Any]]  # [{word, accuracy, error, sounds?: [{letters, sound, accuracy, native, weak}]}]
    tip: str = ""  # how to make the weakest sound, if one stood out
    lowest: float | None = None  # the lowest score of any sound


# Scores an answer: (audio, reference text) -> (overall, per-word [{word, accuracy, error}],
# per-word per-sound accuracies). None when pronunciation scoring isn't available.
PronScorer = Callable[[Audio, str], "tuple[float, list[dict[str, Any]], list[list[float]]] | None"]


@dataclass
class Step:
    id: int
    kind: str  # intro | listen | say | hear | recall | mix | type | read | speech | dialogue | turn | done
    item_id: str = ""
    es: str = ""
    en: str = ""
    notes: str = ""
    audio: list[Path] = field(default_factory=list)  # clips to play (listen: one per voice)
    slow_audio: Path | None = None  # listen: the teacher's clip, slowed down
    prompt_audio: bool = True  # play the audio before the learner answers
    position: int = 0  # 1-based, for "3 of 12"
    total: int = 0
    phase_title: str = ""
    choices: list[str] = field(default_factory=list)  # hear: meanings to pick from
    goals: list[str] = field(default_factory=list)  # intro
    examples: list[str] = field(default_factory=list)  # intro: example words, one clip each in audio
    task: str = ""  # speech: count_words | spot | repeat
    pieces: list[dict[str, Any]] = field(default_factory=list)  # word: the build-up [{es, scored, audio, slow}]
    lines: list[dict[str, Any]] = field(default_factory=list)  # dialogue: all lines; turn: the line before
    chat: dict[str, Any] | None = None  # chat: character, task, hints, turn count; fix: what was said
    table: list[dict[str, Any]] = field(default_factory=list)  # pattern: [{who, who_es, form, parts, audio}]
    summary: dict[str, Any] | None = None


@dataclass
class Target:
    """What a spoken answer is checked against."""
    expected: str
    accept: tuple[str, ...]
    audio_text: str  # what the model clip says
    item: Item | None = None  # None for connected speech and dialogue lines


@dataclass
class Feedback:
    verdict: str  # correct | near_miss | wrong | unclear | alternative
    heard: str
    expected: str
    note: str = ""
    differing: list[str] = field(default_factory=list)
    retry: bool = False  # learner should answer this step again
    revealed: bool = False  # answer shown after the last try
    rating: str = ""  # FSRS rating for recall steps
    pron: PronScore | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


REVIEW_TITLES = {"mix": "Recall round", "hear": "Quick listening", "type": "Type it", "read": "Read it"}
PHASE_TITLES = {
    "listen": "Listen",
    "say": "Say it",
    "hear": "What does it mean?",
    "speech": "Natural speed",
    "dialogue": "Conversation",
    "turn": "Your turn",
    "recall": "Remember it",
    "mix": "Mixed review",
    "type": "Type it",
    "read": "Read it",
    "chat": "Talk",
    "drill": "Sound practice",
    "fix": "Say it better",
    "situation": "Situations",
    "swap": "Swap roles",
    "cando": "Can you do it?",
    "build": "Make your own",
    "word": "Hard words",
    "text": "Texting",
    "sound": "Sounds",
    "spell": "Spelling",
    "pattern": "Who?",
    "who": "Who is it?",
    "person": "Change the person",
}


class LessonSession:
    def __init__(
        self,
        course: Course,
        lesson_id: int,
        store: Store,
        stt: SpeechToText,
        voice: Voice,
        pron: PronScorer | None = None,
        language: str = "es",
        rng: random.Random | None = None,
        state: dict[str, Any] | None = None,
        sound_tips: dict[str, Any] | None = None,
        partner: Any = None,
        practice: dict[str, Any] | None = None,
        texter: Any = None,
    ) -> None:
        """Start a new session, or with `state` (from `state()`), pick up a saved one.
        With `practice` (from practice_spec), a practice round instead of a lesson."""
        self.course = course
        self.checker = checker_for(course.language_profile)
        self.practice_round = practice if practice is not None else (state or {}).get("practice")
        # Lesson 0, sounds and letters: its own words, no review cards (engine/sounds.py).
        self.sounds = sounds_lesson(course) if lesson_id == SOUNDS_LESSON and not self.practice_round else None
        if self.practice_round:
            self.lesson = practice_lesson(course, self.practice_round)
        else:
            self.lesson = self.sounds.lesson if self.sounds else course.lessons[lesson_id]
        self.store = store
        self.scheduler = ReviewScheduler(store)
        self.stt = stt
        self.voice = voice
        self.pron = pron
        self.word_pron = pron  # syllable help scores even where answers aren't (practice rounds)
        self.language = language
        # A tip is text, or {tip, hard, soft, hard_after} for sounds that change with position.
        self.sound_tips = {k: v if isinstance(v, str) else v.get("tip", "") for k, v in (sound_tips or {}).items()}
        self._position_tips = {k: v for k, v in (sound_tips or {}).items() if isinstance(v, dict)}
        self.partner = partner  # ChatPartner for the end-of-lesson conversation, or None
        self.texter = texter  # TextPartner for the texting exercise, or None
        self._chat: dict[str, Any] | None = None
        self._texting: dict[str, Any] | None = None
        self._carry: dict[str, Any] = {}  # from the last lesson's note: review_first, sound_drill, for_today
        self.rng = rng or random.Random()
        self.name = store.get_setting("learner_name")
        self._native: dict[str, tuple[float, list[list[float]]] | None] = {}
        self._alternatives_given = 0
        self._answer_heard = False
        self._undo: dict[str, Any] | None = None  # how to take back the last wrong pick
        self._last_log_id: int | None = None
        self._shown_at = time.monotonic()

        if state is not None:
            self.session_id = int(state["session_id"])
            self.started = datetime.fromisoformat(state["started"])
            self._queue = [tuple(q) for q in state["queue"]]
            self._relearns = dict(state["relearns"])
            self._tries = int(state["tries"])
            self._hint_used = bool(state["hint_used"])
            self._alternatives_given = int(state.get("alternatives_given", 0))
            self._answer_heard = bool(state.get("answer_heard", False))
            self._undo = state.get("undo")
            self._chat = state.get("chat")
            self._texting = state.get("text")
            self._carry = state.get("carry") or {}
            self._step_counter = int(state["step_counter"])
            self.results = list(state["results"])
            self.finished = bool(state["finished"])
            self.current = self._build_step()
            return

        self.session_id = store.start_session(PRACTICE_LESSON if self.practice_round else lesson_id,
                                              track=not self.practice_round)
        self.started = datetime.now()
        self._carry = {} if self.practice_round or self.sounds else self._take_note()  # the note is for the next lesson
        self._queue: list[tuple[str, str]] = self._plan()  # (kind, item_id)
        self._relearns: dict[str, int] = {}
        self._tries = 0
        self._hint_used = False
        self._step_counter = 0
        self.results: list[dict[str, Any]] = []
        self.finished = False
        self.current: Step = self._next_step()
        self._save()

    # --- saving and resuming --------------------------------------------------------
    def state(self) -> dict[str, Any]:
        """Everything needed to pick this session up later (JSON-safe)."""
        return {
            "version": STATE_VERSION,
            "lesson_id": self.lesson.id,
            "session_id": self.session_id,
            "started": self.started.isoformat(),
            "queue": [list(q) for q in self._queue],
            "relearns": self._relearns,
            "tries": self._tries,
            "hint_used": self._hint_used,
            "alternatives_given": self._alternatives_given,
            "answer_heard": self._answer_heard,
            "undo": self._undo,
            "chat": self._chat,
            "text": self._texting,
            "carry": self._carry,
            "step_counter": self._step_counter,
            "results": self.results,
            "finished": self.finished,
            "practice": self.practice_round,
        }

    def _save(self) -> None:
        self.store.save_session_state(self.session_id, json.dumps(self.state()))

    @classmethod
    def resume(cls, session_id: int, course: Course, store: Store, stt: SpeechToText, voice: Voice,
               pron: PronScorer | None = None, language: str = "es",
               sound_tips: dict[str, Any] | None = None, partner: Any = None,
               texter: Any = None) -> "LessonSession | None":
        """Load a saved session, or None if there's no saved state for it."""
        raw = store.session_state(session_id)
        if not raw:
            return None
        state = json.loads(raw)
        lesson_ok = state.get("lesson_id") in course.lessons or (
            state.get("lesson_id") == SOUNDS_LESSON and bool(course.sounds.get("sounds")))
        if state.get("version") != STATE_VERSION or not lesson_ok:
            return None
        if state.get("practice") and any(lid not in course.lessons or n >= len(course.lessons[lid].builds)
                                         for lid, n in state["practice"].get("builds", [])):
            return None
        if any(k in ("who", "person") and _form_card(course, k, key) is None for k, key in state["queue"]):
            return None  # the course changed under a saved session
        return cls(course, state["lesson_id"], store, stt, voice, pron=pron, language=language, state=state,
                   sound_tips=sound_tips, partner=partner, texter=texter)

    # --- plan ---------------------------------------------------------------------
    def _plan(self) -> list[tuple[str, str]]:
        if self.sounds:
            return [("intro", "")] + list(self.sounds.plan)
        new = [it.id for it in self.lesson.new_items]
        for item_id in new:
            self.scheduler.introduce(item_id)
        if self.practice_round:
            return self._practice_plan()
        if self.lesson.review:
            return self._review_plan()
        known = set(self.course.items)
        due: list[tuple[str, str]] = []
        new_text = {"write": 0, "read": 0}
        for d in self.scheduler.due():  # most at risk first
            if d.facet not in KIND_OF_FACET or d.item_id not in known or d.item_id in new:
                continue
            if d.facet in ("write", "read") and self.scheduler.is_new(d.item_id, d.facet):
                # Unreviewed cards all look most at risk; take a few at a time so they
                # don't crowd out the reviews that are really due.
                if new_text[d.facet] >= MAX_NEW_TEXT[d.facet]:
                    continue
                new_text[d.facet] += 1
            due.append((KIND_OF_FACET[d.facet], d.item_id))
        # The last lesson's note may bring some items back first (missed, or keep missing).
        forced = [i for i in self._carry.get("review_first", [])
                  if i in known and i not in new and self.store.get_card(i, "produce")][:MAX_DUE]
        due = [d for d in due if not (d[0] == "mix" and d[1] in forced)][: MAX_DUE - len(forced)]
        plan: list[tuple[str, str]] = []
        for start in range(0, len(new), GROUP_SIZE):
            group = new[start : start + GROUP_SIZE]
            plan += [("listen", i) for i in group] + [("say", i) for i in group]
            for kind in ("hear", "recall"):
                order = list(group)
                self.rng.shuffle(order)
                plan += [(kind, i) for i in order]
        mix = [("mix", i) for i in new] + due
        self.rng.shuffle(mix)
        mix = [("mix", i) for i in forced] + mix
        extra = [("build", str(n)) for n in range(len(self.lesson.builds))]
        extra += [("speech", str(n)) for n in range(len(self.lesson.connected_speech))]
        if self.lesson.dialogue:
            extra.append(("dialogue", ""))
            extra += [("turn", str(n)) for n, line in enumerate(self.lesson.dialogue)
                      if line.speaker == self.lesson.learner_role]
        if self.partner is not None and self.lesson.id >= CHAT_FROM_LESSON:
            extra.append(("chat", ""))
        if self.texter is not None and self.lesson.id >= TEXT_FROM_LESSON:
            extra.append(("text", ""))
        drill = [("drill", i) for i in self._drill_items(self._carry.get("sound_drill"))]
        return [("intro", "")] + drill + plan + self._forms_plan() + mix + extra

    def _review_plan(self) -> list[tuple[str, str]]:
        """A unit review: the unit's weakest items recalled worst first, all of them heard
        in other voices, due typing and reading cards, situations, natural-speed lines, the
        dialogue and then with the roles swapped, a longer conversation, the can-do check."""
        lesson = self.lesson
        unit = [it.id for lid in lesson.review_lessons if lid in self.course.lessons
                for it in self.course.lessons[lid].new_items if self.store.get_card(it.id, "produce")]
        forced = [i for i in self._carry.get("review_first", []) if i in unit]
        weakest = forced + [i for i in self._weakest(unit) if i not in forced]
        plan: list[tuple[str, str]] = [("mix", i) for i in weakest[:REVIEW_RECALL]]
        hear = [("hear", i) for i in unit if self.store.get_card(i, "recognize")]
        self.rng.shuffle(hear)
        plan += hear
        text: list[tuple[str, str]] = []
        new_text = {"write": 0, "read": 0}
        for d in self.scheduler.due():
            if d.facet not in new_text or d.item_id not in self.course.items:
                continue
            if self.scheduler.is_new(d.item_id, d.facet):
                if new_text[d.facet] >= MAX_NEW_TEXT[d.facet]:
                    continue
                new_text[d.facet] += 1
            text.append((KIND_OF_FACET[d.facet], d.item_id))
        plan += text[:REVIEW_TEXT]
        plan += self._forms_plan()
        plan += [("situation", str(n)) for n in range(len(lesson.situations))]
        plan += [("speech", str(n)) for n in range(len(lesson.connected_speech))]
        if lesson.dialogue:
            plan.append(("dialogue", ""))
            plan += [("turn", str(n)) for n, ln in enumerate(lesson.dialogue) if ln.speaker == lesson.learner_role]
            plan += [("swap", str(n)) for n, ln in enumerate(lesson.dialogue) if ln.speaker != lesson.learner_role]
        if self.partner is not None:
            plan.append(("chat", ""))
        if self.texter is not None and lesson.id >= TEXT_FROM_LESSON:
            plan.append(("text", ""))
        if lesson.can_do:
            plan.append(("cando", ""))
        drill = [("drill", i) for i in self._drill_items(self._carry.get("sound_drill"))]
        return [("intro", "")] + drill + plan

    def _practice_plan(self) -> list[tuple[str, str]]:
        """A practice round: up to PRACTICE_CARDS review cards (missed earlier today, then
        due, then weakest), the make-your-own prompts, then a short conversation."""
        known = {it.id for it in self.course.items_up_to(self.lesson.id)}
        cards: list[tuple[str, str]] = []
        text = 0

        def add(kind: str, item_id: str, room: int = PRACTICE_CARDS) -> None:
            nonlocal text
            if item_id not in known or (kind, item_id) in cards or len(cards) >= room:
                return
            if kind in ("type", "read"):
                if text >= PRACTICE_TEXT:
                    return
                text += 1
            cards.append((kind, item_id))

        midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        missed = [r[0] for r in self.store.db.execute(
            "SELECT item_id FROM review_log WHERE facet='produce' AND rating=1 AND at >= ? "
            "GROUP BY item_id ORDER BY MAX(at) DESC", (iso(midnight),))]
        room = PRACTICE_CARDS - PRACTICE_HEAR
        for item_id in missed[:PRACTICE_MISSED]:
            add("mix", item_id, room)
        for d in self.scheduler.due():  # most at risk first; waiting typing/reading cards too
            if d.facet in KIND_OF_FACET:
                add(KIND_OF_FACET[d.facet], d.item_id, room)
        weakest = self._weakest([i for i in known if self.store.get_card(i, "produce")])
        for item_id in [i for i in weakest if self.store.get_card(i, "recognize")]:
            if sum(1 for k, _ in cards if k == "hear") >= PRACTICE_HEAR:
                break
            add("hear", item_id)
        for item_id in weakest:
            add("mix", item_id)
        self.rng.shuffle(cards)
        plan: list[tuple[str, str]] = [("intro", "")] + cards
        plan += [("build", str(n)) for n in range(len(self.lesson.builds))]
        forms = [tuple(c) for c in (self.practice_round or {}).get("forms", [])]
        seen = set(json.loads(self.store.get_setting(PATTERNS_SEEN) or "[]"))
        wanted = {_form_card(self.course, k, key).pattern for k, key in forms}
        plan += [("pattern", p.id) for p in self.course.patterns.values() if p.id in wanted and p.id not in seen]
        plan += forms
        plan += [("word", str(n)) for n in range(len((self.practice_round or {}).get("words", [])))]
        if self.partner is not None and self.lesson.dialogue:
            plan.append(("chat", ""))
        return plan

    def _forms_plan(self) -> list[tuple[str, str]]:
        """The "who?" tables not shown yet (patterns up to this lesson), then the lesson's
        who-is-it and change-the-person cards, plus earlier ones for any pattern the last
        note asked to practise. Hearing comes before saying (processing instruction)."""
        lesson = self.lesson
        seen = set(json.loads(self.store.get_setting(PATTERNS_SEEN) or "[]"))
        tables = [("pattern", p.id) for p in self.course.patterns.values()
                  if p.lesson_id <= lesson.id and p.id not in seen]
        cards = [(kind, f"{lesson.id}.{n}") for kind, of in (("who", lesson.who_cards), ("person", lesson.person_cards))
                 for n in range(len(of))]
        asked = [pid for pid in self._carry.get("form_practice") or [] if pid in self.course.patterns]
        if asked:
            pool = [(kind, f"{l.id}.{n}") for l in self.course.lessons.values() if l.id < lesson.id
                    for kind, of in (("who", l.who_cards), ("person", l.person_cards))
                    for n, c in enumerate(of) if c.pattern in asked]
            self.rng.shuffle(pool)
            cards += pool[:FORM_PRACTICE]
        who = [c for c in cards if c[0] == "who"]
        person = [c for c in cards if c[0] == "person"]
        self.rng.shuffle(who)
        self.rng.shuffle(person)
        return tables + who + person

    def _weakest(self, item_ids: list[str]) -> list[str]:
        """Items, weakest first: lowest chance of recall now (FSRS), less for each past
        session in which the item was missed."""
        missed: dict[str, int] = {}
        for item_id, n in self.store.db.execute(
                "SELECT item_id, COUNT(DISTINCT session_id) FROM review_log WHERE facet='produce' AND rating=1 "
                "GROUP BY item_id"):
            missed[item_id] = int(n)

        def score(item_id: str) -> float:
            r = self.scheduler.retrievability(item_id, "produce")
            return (1.0 if r is None else r) - 0.15 * missed.get(item_id, 0)
        return sorted(item_ids, key=score)

    def _take_note(self) -> dict[str, Any]:
        """The changes the tutor's note on the last lesson asked for (applied once)."""
        row = self.store.pending_note()
        if row is None:
            return {}
        try:
            note = json.loads(row["note"])
        except (TypeError, ValueError):
            return {}
        self.store.mark_note_applied(row["session_id"], self.session_id)
        adjust = note.get("adjust") or {}
        return {"from_session": row["session_id"], "for_today": note.get("for_tomorrow", ""),
                "review_first": list(adjust.get("review_first") or []), "sound_drill": adjust.get("sound_drill"),
                "form_practice": list(adjust.get("form_practice") or [])}

    def _drill_items(self, sound: str | None) -> list[str]:
        """Up to DRILL_ITEMS taught phrases with `sound` in them, shortest first."""
        if not sound:
            return []
        new = {it.id for it in self.lesson.new_items}
        found = []
        for it in self.course.items_up_to(self.lesson.id):
            if it.id in new or not self.store.get_card(it.id, "produce"):
                continue
            words = _words(self._text(it.es.split(" / ")[0]))
            sounds = [seg.sound for w in words for seg in (segments(w, self.language) or [])]
            if sound in sounds:
                found.append((len(words), it.id))
        return [i for _, i in sorted(found)[:DRILL_ITEMS]]

    def _item(self, item_id: str) -> Item:
        if self.sounds and item_id in self.sounds.items:
            return self.sounds.items[item_id]
        return self.course.item(item_id)

    def _text(self, text: str) -> str:
        return personalise(text, self.name)

    def _audio_text(self, item: Item) -> str:
        # "chamo / chama": read as two words with a pause, not "chamo slash chama".
        return self._text(item.say or item.es).replace(" / ", ", ")

    # --- steps --------------------------------------------------------------------
    def _next_step(self) -> Step:
        self._tries = 0
        self._hint_used = False
        self._alternatives_given = 0
        self._answer_heard = False
        self._step_counter += 1
        return self._build_step()

    def _build_step(self) -> Step:
        """The step at the front of the queue (or the summary), without advancing."""
        if not self._queue:
            return self._finish()
        kind, item_id = self._queue[0]
        if kind == "intro":
            return self._intro_step()
        if kind in EXTRA_KINDS:
            step = self._extra_step(kind, item_id)
            if self.sounds and kind == "build":  # lesson 0: spell a word out loud
                step.phase_title, step.position, step.total = self.sounds.place(kind, item_id)
            return step
        item = self._item(item_id)
        if kind == "drill":
            remaining = sum(1 for k, _ in self._queue if k == "drill")
            done = sum(1 for r in self.results if r["kind"] == "drill")
        elif self._in_mix():
            # The mixed round counts as one phase across the lesson.
            remaining = sum(1 for k, _ in self._queue if k not in EXTRA_KINDS)
            done = sum(1 for r in self.results if r.get("mixed") and r["final"])
        else:
            # Count within the item's group.
            members = set(self._group_of(item.id))
            remaining = sum(1 for k, i in self._queue if k == kind and i in members)
            done = sum(1 for r in self.results
                       if r["kind"] == kind and r["final"] and not r.get("mixed") and r["item_id"] in members)
        choices: list[str] = []
        slow_audio = None
        if kind == "listen":
            slow_audio = self.voice.say(self._audio_text(item), role="teacher", slow=True)
            audio = [
                self.voice.say(self._audio_text(item), role="listening", variant=self._variant(item, v))
                for v in range(LISTEN_VOICES)
            ]
        elif kind == "hear":
            audio = [self.voice.say(self._audio_text(item), role="listening", variant=self._hear_variant(item))]
            choices = self._choices(item)
        elif kind == "read":
            audio = [self.voice.say(self._audio_text(item), role="teacher")]  # played after the answer
            choices = self._choices(item)
        else:
            audio = [self.voice.say(self._audio_text(item), role="teacher")]
        step = Step(
            id=self._step_counter,
            kind=kind,
            slow_audio=slow_audio,
            item_id=item.id,
            es=self._text(item.es),
            en=item.en,
            notes=item.notes,
            audio=audio,
            prompt_audio=kind not in (*PRODUCE_KINDS, "read"),
            position=done + 1,
            total=done + remaining,
            phase_title=self._phase_title(kind, item),
            choices=choices,
        )
        if kind in WHOLE_KINDS and item.whole_es:
            step.en, step.es = item.whole_en, self._text(item.whole_es)
            step.audio = [self.voice.say(self._text(item.whole_es), role="teacher")]
        if kind == "drill":
            sound = self._carry.get("sound_drill") or ""
            tip = self.sound_tips.get(sound, "")
            step.phase_title = f"{PHASE_TITLES['drill']} · {sound}"
            step.notes = f"From your last lesson: the {sound} sound. {tip}".strip()
        if self.sounds:
            step.phase_title, step.position, step.total = self.sounds.place(kind, item_id)
            if kind == "spell":
                step.prompt_audio = True
        self._shown_at = time.monotonic()
        return step

    def _sound_step(self, key: str) -> Step:
        """Lesson 0: a sound's tip, the sound on its own and its words (or the alphabet);
        each entry plays when tapped. Moved past with advance()."""
        sec = self.sounds.sections[key]
        title, position, total = self.sounds.place("sound", key)
        step = Step(id=self._step_counter, kind="sound", item_id=key, phase_title=title, en=title.split(" · ")[-1],
                    notes=sec.tip, examples=list(sec.shown),
                    audio=[self.voice.say(t, role="teacher") for t in sec.spoken],
                    prompt_audio=key != "names", position=position, total=total)  # the sound plays on its own first
        self._shown_at = time.monotonic()
        return step

    def _practice_goals(self) -> list[str]:
        """What this round has (no make-your-own before unit 2, no talk without the tutor)."""
        kinds = {k for k, _ in self._queue}
        return [g for g, k in zip(PRACTICE_GOALS, (None, "build", "person", "word", "chat"))
                if k is None or k in kinds or (k == "person" and "who" in kinds)]

    def _intro_step(self) -> Step:
        lesson = self.lesson
        step = Step(
            id=self._step_counter,
            kind="intro",
            en=lesson.title,
            notes=lesson.pronunciation_focus,
            goals=self._practice_goals() if self.practice_round else list(lesson.goals),
            examples=list(lesson.sound_examples),
            audio=[self.voice.say(w, role="teacher") for w in lesson.sound_examples],
            prompt_audio=False,
            phase_title="Practice" if self.practice_round else f"Lesson {SHOWN_AS if self.sounds else lesson.id}",
            summary={"for_today": self._fill(self._carry.get("for_today", ""), english=True),
                     "drill": self._carry.get("sound_drill") if any(k == "drill" for k, _ in self._queue) else None}
            if self._carry else None,
        )
        self._shown_at = time.monotonic()
        return step

    # --- natural speed and the conversation ----------------------------------------
    def _extra_step(self, kind: str, key: str) -> Step:
        lesson = self.lesson
        if kind == "sound":
            return self._sound_step(key)
        if kind == "chat":
            return self._chat_step()
        if kind == "text":
            return self._text_step()
        if kind == "fix":
            return self._fix_step(int(key))
        if kind == "cando":
            step = Step(id=self._step_counter, kind="cando", item_id="cando", phase_title=PHASE_TITLES["cando"],
                        goals=list(lesson.can_do), prompt_audio=False, position=1, total=1)
            self._shown_at = time.monotonic()
            return step
        remaining = sum(1 for k, _ in self._queue if k == kind)
        done = sum(1 for r in self.results if r["kind"] == kind and r["final"])
        step = Step(id=self._step_counter, kind=kind, item_id=f"{kind}:{key}", position=done + 1,
                    total=done + remaining, phase_title=PHASE_TITLES[kind], prompt_audio=True)
        if kind == "speech":
            n = int(key)
            cs = lesson.connected_speech[n]
            text = self._fill(cs.es)
            step.es, step.notes, step.task = text, cs.notes, cs.task
            step.audio = [self.voice.say(self._fill(cs.es, audio=True), role="listening",
                                         variant=(lesson.id * 5 + n * 3) % 13 + 1)]
            rng = random.Random(f"{self.session_id}-{step.item_id}")
            if cs.task == "count_words":
                count = len(_words(text))
                low = max(1, min(count - 1, count - rng.randint(0, 2)))
                step.choices = [str(c) for c in range(low, low + 4)]
                step.en = str(count)
            elif cs.task == "spot":
                # Shown like the other choices (first form, no "..."), so its look doesn't give it away.
                step.en = self._fill(cs.target.split(" / ")[0].replace("...", "").replace("…", "").strip())
                said = _normal(text)
                # Review lessons have no new items: take the distractors from the lessons reviewed.
                pool = lesson.new_items or [it for lid in lesson.review_lessons if lid in self.course.lessons
                                            for it in self.course.lessons[lid].new_items]
                others = [self._fill(it.es.split(" / ")[0].replace("...", "").strip()) for it in pool]
                others = [o for o in dict.fromkeys(others)
                          if o and _normal(o) not in said and _normal(step.en) not in _normal(o)
                          and _normal(o) != _normal(step.en)]
                rng.shuffle(others)
                step.choices = [step.en, *others[: CHOICES - 1]]
                rng.shuffle(step.choices)
        elif kind == "dialogue":
            step.notes = _without_name_note(lesson.dialogue_setting)
            step.lines = [{"speaker": ln.speaker, "es": self._fill(ln.es), "en": self._fill(ln.en, english=True),
                           "you": ln.speaker == lesson.learner_role} for ln in lesson.dialogue]
            step.audio = [self._line_audio(ln) for ln in lesson.dialogue]
            step.prompt_audio = False  # the learner presses play
        elif kind == "word":
            word, weak, *sound = self.practice_round["words"][int(key)]
            step.es, step.pieces = word, self.word_pieces(word, weak)
            step.notes = self._word_tip(word, weak, sound[0] if sound else None)
            step.prompt_audio = False  # each piece plays as it appears
        elif kind == "pattern":
            p = self.course.patterns[key]
            rows = verb_forms.table(self.course, p)
            step.en, step.notes, step.prompt_audio = p.title, p.notes, False  # each row plays when tapped
            step.audio = [self.voice.say(f"{r['who_es'].split(' / ')[0]} {r['form']}".strip(), role="teacher")
                          for r in rows]
            step.table = [{**r, "audio": n} for n, r in enumerate(rows)]
        elif kind == "who":
            card = _form_card(self.course, kind, key)
            p = self.course.patterns[card.pattern]
            step.es, step.en, step.notes, step.task = self._fill(card.es), self._fill(card.en, english=True), card.notes, p.id
            step.choices = [label for _, label in verb_forms.choices(self.course, p)]
            step.audio = [self.voice.say(self._fill(card.es, audio=True), role="listening",
                                         variant=1 + (sum(map(ord, key)) + self._step_counter) % 40 + LISTEN_VOICES)]
        elif kind == "person":
            card = _form_card(self.course, kind, key)
            step.en, step.es, step.notes, step.task = card.en, self._fill(card.es), card.notes, card.start
            step.audio = [self.voice.say(self._fill(card.es, audio=True), role="teacher")]
            step.prompt_audio = False  # played after the answer
        elif kind == "build":
            b = lesson.builds[int(key)]
            step.en, step.es, step.notes, step.task = b.en, self._fill(b.es), b.notes, b.frame
            step.audio = [self.voice.say(self._fill(b.es, audio=True), role="teacher")]
            step.prompt_audio = False  # played after the answer
        elif kind == "situation":
            sit = lesson.situations[int(key)]
            step.en, step.es, step.notes = sit.en, self._fill(sit.es), sit.notes
            step.audio = [self.voice.say(self._fill(sit.es, audio=True), role="teacher")]  # a good answer
            step.prompt_audio = False  # played after the answer
        else:  # turn, or swap: one of the other speakers' lines
            n = int(key)
            line = lesson.dialogue[n]
            if kind == "swap":
                step.task = line.speaker  # whose line the learner says
            step.es, step.en, step.notes = self._fill(line.es), self._fill(line.en, english=True), _without_name_note(lesson.dialogue_setting)
            before = lesson.dialogue[n - 1] if n > 0 and lesson.dialogue[n - 1].speaker != line.speaker else None
            if before is not None:
                step.lines = [{"speaker": before.speaker, "es": self._fill(before.es),
                               "en": self._fill(before.en, english=True), "you": False}]
                step.audio.append(self._line_audio(before))
            step.audio.append(self._line_audio(line))  # the model answer is always last
        self._shown_at = time.monotonic()
        return step

    def _line_audio(self, line: Any) -> Path:
        """A dialogue line in its speaker's voice; the learner's lines use the teacher."""
        text = self._fill(line.es, audio=True)
        if line.speaker == self.lesson.learner_role:
            return self.voice.say(text, role="teacher")
        return self.voice.say(text, role="listening", variant=self._speaker_variant(line.speaker))

    def _speaker_variant(self, speaker: str) -> int:
        # The listening pool alternates women's (even) and men's (odd) voices; index 0 is
        # the teacher, kept for the learner's lines. Speakers without a set gender alternate.
        others = sorted({ln.speaker for ln in self.lesson.dialogue if ln.speaker != self.lesson.learner_role})
        base = 2 * (self.lesson.id % 5 + 1)  # 2..10: a different pair each lesson
        used: list[int] = []
        for sp in others:
            want = self.lesson.speakers.get(sp) or ("female" if len(used) % 2 == 0 else "male")
            v = base + (1 if want == "male" else 0)
            while v in used:
                v += 2
            used.append(v)
            if sp == speaker:
                return v
        return base

    def _fill(self, text: str, audio: bool = False, check: bool = False, english: bool = False) -> str:
        """Put the learner's name into {name}. Without a name: "..." (anything) for
        checking, nothing for audio, "(your name)" for display."""
        if self.name:
            return personalise(text, self.name)
        if audio:
            return re.sub(r",?\s*\{name\}", "", text)
        return text.replace("{name}", "..." if check else "(your name)")

    def _target(self, kind: str, key: str) -> Target:
        if kind == "speech":
            cs = self.lesson.connected_speech[int(key)]
            return Target(self._fill(cs.es), (), self._fill(cs.es, audio=True))
        if kind in ("turn", "swap"):
            line = self.lesson.dialogue[int(key)]
            return Target(self._fill(line.es, check=True), (), self._fill(line.es, audio=True))
        if kind == "person":
            card = _form_card(self.course, kind, key)
            return Target(self._fill(card.es, check=True), tuple(self._fill(a, check=True) for a in card.accept),
                          self._fill(card.es, audio=True))
        if kind in ("situation", "build"):
            sit = (self.lesson.situations if kind == "situation" else self.lesson.builds)[int(key)]
            return Target(self._fill(sit.es, check=True), tuple(self._fill(a, check=True) for a in sit.accept),
                          self._fill(sit.es, audio=True))
        if kind == "fix":
            better = self._chat["takeaways"][int(key)]["better"]
            return Target(self._fill(better, check=True), (), self._fill(better, audio=True))
        item = self._item(key)
        if kind in WHOLE_KINDS and item.whole_es:
            # The fragment on its own ("es de" for "Ella es de Venezuela.") still counts.
            return Target(self._text(item.whole_es), (self._text(item.es), *item.accept),
                          self._text(item.whole_es), item)
        return Target(self._text(item.es), item.accept, self._audio_text(item), item)

    def _in_mix(self) -> bool:
        """True once only the mixed round is left."""
        return not any(k in ("listen", "say", "recall") for k, _ in self._queue)

    def _group_of(self, item_id: str) -> list[str]:
        """Today's group containing item_id ([] for older items)."""
        new = [it.id for it in self.lesson.new_items]
        if item_id not in new:
            return []
        start = new.index(item_id) // GROUP_SIZE * GROUP_SIZE
        return new[start : start + GROUP_SIZE]

    def _phase_title(self, kind: str, item: Item) -> str:
        if self.lesson.review:
            return REVIEW_TITLES.get(kind, PHASE_TITLES[kind])
        new = [it.id for it in self.lesson.new_items]
        groups = -(-len(new) // GROUP_SIZE)
        if self._in_mix():
            return PHASE_TITLES["mix"]
        if item.id not in new or groups < 2:
            return PHASE_TITLES[kind]
        return f"Group {new.index(item.id) // GROUP_SIZE + 1} of {groups} · {PHASE_TITLES[kind]}"

    def _variant(self, item: Item, v: int) -> int:
        # The first voice in the pool (the teacher) first, then two more from the pool,
        # moving along it item by item so the lesson covers many speakers.
        if v == 0:
            return 0
        index = [it.id for it in self.lesson.new_items].index(item.id)
        return 1 + index * (LISTEN_VOICES - 1) + (v - 1)

    def _hear_variant(self, item: Item) -> int:
        # A voice not used for this item in the listen step, so recognition isn't tied to one speaker.
        return 1 + (sum(map(ord, item.id)) + self._step_counter) % 40 + LISTEN_VOICES

    def _choices(self, item: Item) -> list[str]:
        """The item's meaning and CHOICES-1 others, in a fixed order for this step
        (rebuilt identically after a restart)."""
        rng = random.Random(f"{self.session_id}-{self._step_counter}-{item.id}")
        avoid = {item.id, *self.course.same_meaning(item.id)}
        today = [it for it in self.lesson.new_items if it.id not in avoid]
        older = [it for it in self.course.items_up_to(self.lesson.id) if it.id not in avoid and it not in today]
        rng.shuffle(today)
        rng.shuffle(older)
        out = [item.en]
        for it in today + older:
            if len(out) == CHOICES:
                break
            if it.en not in out:
                out.append(it.en)
        rng.shuffle(out)
        return out

    def advance(self) -> Step:
        """Move past an intro or listen step."""
        if self.current.kind == "chat" and self._chat and self._chat.get("ended"):
            return self._end_chat()
        if self.current.kind == "text" and self._texting and self._texting.get("ended"):
            return self._end_text()
        if self.current.kind not in ("intro", "listen", "dialogue", "word", "sound", "pattern"):
            raise ValueError(f"step {self.current.kind!r} needs an answer, not advance()")
        self._undo = None
        if self.current.kind == "pattern":
            seen = json.loads(self.store.get_setting(PATTERNS_SEEN) or "[]")
            pid = self.current.item_id.split(":", 1)[1]
            self.store.set_setting(PATTERNS_SEEN, json.dumps(sorted({*seen, pid})))
        self.results.append({"kind": self.current.kind, "item_id": self.current.item_id, "final": True, "mixed": False})
        self._queue.pop(0)
        self.current = self._next_step()
        self._save()
        return self.current

    def skip(self) -> Step:
        """Give up on the current step (counts as not remembered for recall)."""
        self._undo = None
        if self.current.kind in RATED_KINDS:
            self._rate(correct=False, revealed=True, heard="", verdict="skipped")
            self._requeue()
        elif self.current.kind != "done":
            self.results.append({"kind": self.current.kind, "item_id": self.current.item_id, "final": True,
                                 "correct": False, "mixed": False})
        if self._queue:
            self._queue.pop(0)
        self.current = self._next_step()
        self._save()
        return self.current

    # --- answers ------------------------------------------------------------------
    def answer(self, audio: Audio, latency_ms: int | None = None) -> tuple[Feedback, Step]:
        """Check a spoken answer to the current say/recall step.

        Returns feedback and the step to show next (the same step on a retry).
        """
        self._undo = None
        fb, step = self._answer(audio, latency_ms)
        self._save()
        return fb, step

    def type_answer(self, text: str, latency_ms: int | None = None) -> tuple[Feedback, Step]:
        """Check a typed answer to the current typing step. Accents and ñ typed as n
        don't make it wrong; the feedback shows the proper spelling."""
        self._undo = None
        step = self.current
        if step.kind not in TYPED_KINDS:
            raise ValueError(f"step {step.kind!r} takes no typed answer")
        target = self._target(step.kind, step.item_id)
        if latency_ms is None:
            latency_ms = int((time.monotonic() - self._shown_at) * 1000)
        result = self.checker.check(target.expected, text, accept=target.accept, spoken=False)
        fb = Feedback(verdict=result.verdict.value, heard=text.strip(), expected=target.expected,
                      note=_check_note(result), differing=result.differing)
        if result.verdict is Verdict.UNCLEAR:
            fb.retry = True
            fb.note = "Type your answer, or press “I don't know”."
            out = (fb, step)
        else:
            out = self._judge(step, target, fb, result, [text], latency_ms, None)
        self._save()
        return out

    def _answer(self, audio: Audio, latency_ms: int | None = None) -> tuple[Feedback, Step]:
        """Check a spoken answer to the current say/recall step.

        Returns feedback and the step to show next (the same step on a retry).
        """
        step = self.current
        if step.kind not in SPOKEN_KINDS or (step.kind == "speech" and step.task != "repeat"):
            raise ValueError(f"step {step.kind!r} takes no spoken answer")
        target = self._target(step.kind, step.item_id.split(":", 1)[-1])
        item, expected = target.item, target.expected
        if latency_ms is None:
            latency_ms = int((time.monotonic() - self._shown_at) * 1000)

        heard = hear_and_check(self.stt, audio, expected, checker=self.checker, accept=target.accept,
                               language=self.language)
        result = heard.result
        fb = Feedback(
            verdict=result.verdict.value,
            heard=heard.transcript.text,
            expected=expected,
            note=_check_note(result),
            differing=result.differing,
        )
        if result.verdict is Verdict.UNCLEAR:
            fb.retry = True
            fb.note = fb.note or "I didn't catch that. Try again."
            return fb, step
        return self._judge(step, target, fb, result, [heard.first_text, heard.transcript.text], latency_ms, audio)

    def _judge(self, step: Step, target: Target, fb: Feedback, result: Any, responses: list[str],
               latency_ms: int, audio: Audio | None) -> tuple[Feedback, Step]:
        """Rate or retry after a spoken or typed answer has been checked."""
        item, expected = target.item, target.expected
        spoken = audio is not None
        # Near misses too: spelled letters ("J. O." for "ye, o") and split words ("diece ocho" for
        # dieciocho, scored 95; lesson 10). A swapped sound ("buenos tardes") scores near 0 and
        # isn't rescued.
        rescue = result.verdict in (Verdict.WRONG, Verdict.NEAR_MISS)
        if spoken and rescue and any(responses):
            # Speech recognition may have misspelled a word that was said right: let the
            # pronunciation score decide, and show it either way.
            open_end = target.expected.rstrip().rstrip(".…").rstrip()  # "es de..." is scored as "es de"
            scored = replace(target, expected=open_end, audio_text=open_end) if "..." in target.expected and \
                "..." not in open_end and "…" not in open_end else target
            fb.pron = self._score(audio, scored, " ".join(responses))
            other = heard_other_item(self.course, self.checker, item.id if item else None, responses)
            if _sounds_alike(fb.pron) and other is None:
                result = replace(result, verdict=Verdict.CORRECT, rule="sound_alike")
                fb.verdict = "correct"
                fb.note = (f"Speech recognition wrote “{fb.heard}”, but your pronunciation score shows "
                           f"you said it.")
        if step.kind in PRODUCE_KINDS and item is not None and not result.correct:
            other = self._same_meaning_answer(item, responses, spoken=spoken)
            if other is not None:
                fb.verdict = "alternative"
                fb.heard = responses[0]
                if self._alternatives_given == 0:
                    # Not a miss: ask for the phrase this card is about, with a small hint.
                    self._alternatives_given += 1
                    self._hint_used = True
                    fb.retry = True
                    fb.note = (f"Also right: {self._text(other.es)} means that too. "
                               f"Here I'm after another way to say it. It starts with “{_first_letters(expected)}…”.")
                    return fb, step
                # Second time: show the one wanted, without counting a miss.
                fb.revealed = True
                fb.note = f"Also right: {self._text(other.es)} means that too. The one I was after:"
                self._tries = max(self._tries, 1) + 1
                fb.rating = self._rate(True, heard=fb.heard, verdict="alternative", latency_ms=latency_ms)
                self._queue.pop(0)
                self.current = self._next_step()
                return fb, self.current

        if step.kind == "situation" and not result.correct and self.partner is not None and any(responses):
            fit = self._situation_fit(int(step.item_id.split(":", 1)[1]), responses[0])
            if fit is not None and fit.fits:
                result = replace(result, verdict=Verdict.CORRECT, rule="situation_fits")
                fb.verdict = "alternative"
                fb.note = f"That works too. {fit.note} Another way:"
            elif fit is not None:
                fb.note = fit.note

        self._tries += 1
        form_note = self._check_form(step, target, result, responses)
        other_answer = step.kind in LINE_KINDS and _normal(result.matched or target.expected) != _normal(target.expected)
        if spoken and fb.pron is None and not other_answer and result.verdict in (Verdict.CORRECT, Verdict.NEAR_MISS):
            # (an accepted other answer isn't scored against the shown one)
            fb.pron = self._score(audio, target, " ".join(responses))

        if result.correct and step.kind in PRODUCE_KINDS and self._answer_heard:
            fb.note = fb.note or "Good. You heard it first, so it will come back later."
            fb.rating = self._rate(False, revealed=True, heard=fb.heard, verdict="after_hearing",
                                   latency_ms=latency_ms, pron=fb.pron)
            self._requeue()
            self._queue.pop(0)
            self.current = self._next_step()
            return fb, self.current

        if result.correct:
            if step.kind in PRODUCE_KINDS:
                fb.rating = self._rate(True, heard=fb.heard, verdict=fb.verdict, latency_ms=latency_ms, pron=fb.pron)
            elif step.kind in ("say", "drill"):
                self._log_say(item, fb)
            else:
                self._log_extra(True, fb.heard)
            self._queue.pop(0)
            self.current = self._next_step()
            return fb, self.current

        if self._tries < MAX_TRIES:
            fb.retry = True
            self._hint_used = self._hint_used or bool(result.differing) or bool(form_note)
            fb.note = f"{form_note[0]} Who is it about? Try again." if form_note else \
                fb.note or _retry_note(result.verdict, result.differing)
            if step.kind == "spell":  # the word is the answer: don't show it before the last try
                fb.note, fb.differing, fb.expected = "Not quite. Listen to the letters again.", [], ""
            return fb, step

        fb.revealed = True
        if form_note:
            fb.note = " ".join(form_note)
        if step.kind in PRODUCE_KINDS:
            fb.rating = self._rate(False, revealed=True, heard=fb.heard, verdict=fb.verdict, latency_ms=latency_ms,
                                   pron=fb.pron)  # kept for review (misheard?), not for hard words
            self._requeue()
        elif step.kind in ("say", "drill"):
            self._log_say(item, fb)
        else:
            self._log_extra(False, fb.heard)
        self._queue.pop(0)
        self.current = self._next_step()
        return fb, self.current

    def _check_form(self, step: Step, target: Target, result: Any, responses: list[str]) -> tuple[str, str] | None:
        """For a step that tests a verb form: log the first try (right, another form of the
        verb, or some other miss) and, for a mix-up, return what to say about it:
        ("Right verb, wrong person: “me llamo” is for I.", "For he / she / you, polite it's “se llama”.")."""
        key = step.item_id.split(":", 1)[-1]
        if step.kind == "person":
            card = _form_card(self.course, "person", key)
            form = (card.pattern, self.course.patterns[card.pattern].form(card.who))
        elif step.kind in PRODUCE_KINDS and target.item is not None:
            form = verb_forms.item_form(self.course, target.item.id)
        else:
            form = None
        if form is None:
            return None
        pid, want = form
        said = None if result.correct else verb_forms.mixup(self.course, pid, want, responses)
        again = any(r["kind"] == step.kind and r["item_id"] == step.item_id for r in self.results)
        if self._tries == 1 and not again:  # a missed card coming back isn't a new first try
            self.store.log_form(self.session_id, pid, want, said or "",
                                "right" if result.correct else "mixup" if said else "other", step.kind, key)
        if not said:
            return None
        p = self.course.patterns[pid]
        return (f"Right verb, wrong person: “{said}” is for {verb_forms.who_label(self.course, p, said)}.",
                f"For {verb_forms.who_label(self.course, p, want)} it's “{want}”.")

    def choose(self, choice: int, latency_ms: int | None = None) -> tuple[Feedback, Step]:
        """Answer a hear step by picking one of its meanings. One try: a second guess
        out of four says little. A wrong pick shows the answer and comes back later."""
        step = self.current
        if not step.choices:
            raise ValueError(f"step {step.kind!r} isn't a choice")
        if not 0 <= choice < len(step.choices):
            raise ValueError("no such choice")
        if latency_ms is None:
            latency_ms = int((time.monotonic() - self._shown_at) * 1000)
        undo = {"queue": [list(q) for q in self._queue], "results": len(self.results),
                "relearns": dict(self._relearns), "step_counter": self._step_counter, "log_id": None, "card": None,
                "form_log": None}
        if step.kind in CHOICE_KINDS:
            stored = self.store.get_card(step.item_id, FACET_OF[step.kind])
            undo["card"] = {"item_id": step.item_id, "facet": FACET_OF[step.kind],
                            "fsrs": stored.fsrs, "due": stored.due.isoformat()} if stored else None
        self._tries = 1
        picked = step.choices[choice]
        if step.kind == "who":  # the choices are persons; the form in the sentence decides
            card = _form_card(self.course, "who", step.item_id.split(":", 1)[1])
            p = self.course.patterns[card.pattern]
            want, picked_form = p.form(card.who), verb_forms.choices(self.course, p)[choice][0]
            correct = picked_form == want
        else:
            correct = picked == step.en
        fb = Feedback(
            verdict="correct" if correct else "wrong",
            heard="",  # the pick is logged; the card shows the Spanish and its meaning
            expected=step.es,
            revealed=not correct,
        )
        if step.kind == "who":  # the card shows the sentence and its meaning afterwards either way
            fb.revealed = False
            undo["form_log"] = self.store.log_form(self.session_id, p.id, want, picked_form,
                                                   "right" if correct else "mixup", "who", step.item_id.split(":", 1)[1])
            if not correct:
                fb.note = (f"You picked “{picked}”. “{picked_form}” is for {picked.lower()}; "
                           f"“{want}” is for {verb_forms.who_label(self.course, p, want)}.")
            self._log_extra(correct, picked)
        elif step.kind in CHOICE_KINDS:
            fb.rating = self._rate(correct, revealed=not correct, heard=picked, verdict=fb.verdict, latency_ms=latency_ms)
            undo["log_id"] = self._last_log_id
            if not correct:
                fb.note = f"You picked “{picked}”."
                self._requeue()
        else:  # natural-speed line: the card shows the sentence afterwards either way
            fb.revealed = False
            if not correct:
                fb.note = f"It's {step.en} words." if step.task == "count_words" else f"The phrase was “{step.en}”."
            self._log_extra(correct, picked)
        self._undo = None if correct else undo
        self._queue.pop(0)
        self.current = self._next_step()
        self._save()
        return fb, self.current

    @property
    def can_undo(self) -> bool:
        return self._undo is not None

    def undo(self) -> Step:
        """Take back the last wrong pick (a slip of the finger): the card's schedule, the
        log entry and the queue go back to how they were, and the step is shown again."""
        u = self._undo
        if u is None:
            raise ValueError("nothing to undo")
        if u["card"]:
            c = u["card"]
            self.store.put_card(c["item_id"], c["facet"], c["fsrs"], datetime.fromisoformat(c["due"]))
        if u["log_id"]:
            self.store.delete_review(u["log_id"])
        if u.get("form_log"):
            self.store.delete_form_log(u["form_log"])
        self._queue = [tuple(q) for q in u["queue"]]
        del self.results[u["results"]:]
        self._relearns = dict(u["relearns"])
        self._step_counter = u["step_counter"]
        self._undo = None
        self.results.append({"kind": "undo", "item_id": self._queue[0][1], "final": False, "mixed": False})
        self._tries = 0
        self._hint_used = False
        self.current = self._build_step()
        self._save()
        return self.current

    def hear_answer(self) -> None:
        """The learner asked to hear the answer during a recall step (after a try).
        They still say it, but it counts as not remembered and comes back later."""
        if self.current.kind not in (*PRODUCE_KINDS, *LINE_KINDS):
            raise ValueError(f"step {self.current.kind!r} has no answer to hear")
        self._answer_heard = True
        self._save()

    def practice(self, item_id: str, audio: Audio) -> Feedback:
        """Check and score an extra try at an item already answered ("say it again").
        Changes nothing: no tries, ratings or schedule."""
        kind, _, key = item_id.rpartition(":")
        target = self._target(kind, key)
        expected = target.expected
        heard = hear_and_check(self.stt, audio, expected, checker=self.checker, accept=target.accept,
                               language=self.language)
        result = heard.result
        fb = Feedback(
            verdict=result.verdict.value,
            heard=heard.transcript.text,
            expected=expected,
            note=_check_note(result),
            differing=result.differing,
        )
        if result.verdict is Verdict.UNCLEAR:
            fb.note = fb.note or "I didn't catch that. Try again."
        else:
            # Scored even when recognition got it wrong: short sounds and letter names are
            # where it guesses most ("m. m. m. m." for "eme, ene, eñe, o").
            fb.pron = self._score(audio, target, heard.transcript.text)
            if result.verdict is not Verdict.CORRECT and _sounds_alike(fb.pron) and heard_other_item(
                    self.course, self.checker, target.item.id if target.item else None, [fb.heard]) is None:
                fb.verdict = "correct"
                fb.note = (f"Speech recognition wrote “{fb.heard}”, but your pronunciation score shows "
                           f"you said it.")
                return fb
        if result.verdict is Verdict.NEAR_MISS and not fb.note:
            fb.note = _retry_note(result.verdict, result.differing).replace(" Try again.", "")
        return fb

    def _same_meaning_answer(self, item: Item, heard: list[str], spoken: bool = True) -> Item | None:
        """Another introduced item, meaning nearly the same, that the learner said instead."""
        for other_id in self.course.same_meaning(item.id):
            if not self._taught(other_id):
                continue
            other = self._item(other_id)
            for text in heard:
                # Spoken, a near miss counts too ("Toro fino" for todo fino): it only asks
                # for the wanted phrase, it doesn't mark the card right.
                v = self.checker.check(self._text(other.es), text, accept=other.accept, spoken=spoken).verdict
                if v is Verdict.CORRECT or (spoken and v is Verdict.NEAR_MISS):
                    return other
        return None

    def _taught(self, item_id: str) -> bool:
        """Taught in an earlier lesson, or already practised (say step) in this one."""
        if self._item(item_id).lesson_id < self.lesson.id:
            return self.store.get_card(item_id, "produce") is not None
        return any(r["kind"] == "say" and r["item_id"] == item_id for r in self.results)

    def _requeue(self) -> None:
        item_id = self.current.item_id
        n = self._relearns.get(item_id, 0)
        if n < MAX_RELEARN:
            self._relearns[item_id] = n + 1
            # Not past the start of the conversation part: missed cards stay in their round.
            limit = next((n for n, (k, _) in enumerate(self._queue) if k in EXTRA_KINDS), len(self._queue))
            self._queue.insert(min(limit, 1 + RELEARN_GAP), (self.current.kind, item_id))

    def _rate(
        self,
        correct: bool,
        *,
        revealed: bool = False,
        heard: str = "",
        verdict: str = "",
        latency_ms: int | None = None,
        pron: PronScore | None = None,
    ) -> str:
        step = self.current
        attempt = Attempt(
            correct=correct,
            tries=max(1, self._tries),
            hint_used=self._hint_used,
            answer_revealed=revealed,
            latency_ms=latency_ms,
            spoken=step.kind in SPOKEN_KINDS,
            pron_close=pron.close if pron else None,
        )
        outcome = self.scheduler.review(
            step.item_id,
            FACET_OF[step.kind],
            attempt,
            session_id=self.session_id,
            phase=step.kind,
            prompt=step.en,
            expected=step.es,
            response=heard,
            verdict=verdict,
            pron=asdict(pron) if pron else None,
        )
        self._last_log_id = outcome.log_id
        rating = outcome.rating.name.lower()
        self.results.append(
            {"kind": step.kind, "item_id": step.item_id, "final": correct or self._relearns.get(step.item_id, 0) >= MAX_RELEARN,
             "correct": correct, "first_try": correct and self._tries == 1, "rating": rating,
             "mixed": self._in_mix()}
        )
        return rating

    def _situation_fit(self, n: int, said: str) -> Any:
        """Ask the tutor whether an answer the lesson doesn't list still fits the scene.
        None when the tutor can't be reached."""
        sit = self.lesson.situations[n]
        p = self.partner
        try:
            return situation_fits(p.llm, language=p.language, dialect=p.dialect, instruction=p.instruction,
                                  scene=sit.en, examples=[sit.es, *sit.accept], said=self._hide_name(said),
                                  session_id=self.session_id)
        except TutorUnavailable as e:
            log.warning("situation check skipped: %s", e)
            return None

    def cando(self, ratings: list[str]) -> Step:
        """The can-do check: the learner rates each statement yes / mostly / not_yet."""
        step = self.current
        if step.kind != "cando":
            raise ValueError(f"step {step.kind!r} isn't the can-do check")
        if len(ratings) != len(self.lesson.can_do) or any(r not in CAN_DO_RATINGS for r in ratings):
            raise ValueError("rate every statement: yes, mostly or not_yet")
        self.results.append({"kind": "cando", "item_id": "cando", "final": True, "mixed": False,
                             "ratings": dict(zip(self.lesson.can_do, ratings))})
        self._undo = None
        self._queue.pop(0)
        self.current = self._next_step()
        self._save()
        return self.current

    def _log_extra(self, correct: bool, response: str) -> None:
        step = self.current
        self.results.append({"kind": step.kind, "item_id": step.item_id, "final": True, "correct": correct,
                             "first_try": correct and self._tries <= 1, "mixed": False, "response": response})

    def _log_say(self, item: Item, fb: Feedback) -> None:
        self.results.append(
            {"kind": self.current.kind, "item_id": item.id, "final": True, "correct": fb.verdict == "correct", "mixed": False,
             "pron": fb.pron.overall if fb.pron else None, "native": fb.pron.native if fb.pron else None,
             "weak_sounds": [x["sound"] for w in (fb.pron.words if fb.pron else []) for x in w.get("sounds", [])
                             if x["weak"]]}
        )

    # --- pronunciation ------------------------------------------------------------
    def _score(self, audio: Audio, target: Target, heard: str = "",
               scorer: PronScorer | None = None) -> PronScore | None:
        scorer = scorer or self.pron
        if scorer is None or "…" in target.expected or "..." in target.expected:
            return None  # placeholders ("me llamo ...") can't be scored word by word
        target = _one_alternative(target, heard)
        text = target.expected
        try:
            got = scorer(audio, text)
            if got is None:
                return None
            native = self._native_score(target, scorer)
        except Exception as e:  # scoring is a bonus; never break the lesson over it
            log.warning("pronunciation scoring failed for %r: %s", text, e)
            return None
        overall, words, sounds = got
        close = pron_close_to_native(overall, native[0], sounds, native[1]) if native else None
        words = [dict(w) for w in words]
        tip = self._label_sounds(words, sounds, native[1] if native else None)
        lowest = min((a for w in sounds for a in w), default=None)
        return PronScore(overall, native[0] if native else None, close, words, tip, lowest)

    def _label_sounds(self, words: list[dict[str, Any]], sounds: list[list[float]],
                      native: list[list[float]] | None) -> str:
        """Name each scored sound (Azure gives Spanish sounds scores but no names) and mark
        the ones well below the teacher's score for the same sound. Returns a tip for the
        weakest, or ""."""
        weakest: tuple[float, str, str, str] | None = None  # (gap, letters, tip, word)
        for wi, (w, scores) in enumerate(zip(words, sounds)):
            segs = segments(w["word"], self.language)
            if not segs or len(segs) != len(scores):
                continue  # labels wouldn't line up
            ref = native[wi] if native and wi < len(native) and len(native[wi]) == len(scores) else None
            out = []
            for k, (seg, acc) in enumerate(zip(segs, scores)):
                target = ref[k] if ref else NATIVE_SOUND_TYPICAL
                gap = target - acc
                # Venezuelans soften s at the end of a syllable; the es-MX scorer would flag it.
                soft_s = seg.sound == "s" and (k == len(segs) - 1 or not is_vowel(segs[k + 1].sound))
                weak = gap >= PRON_SOUND_GAP and not soft_s
                out.append({"letters": seg.letters, "sound": seg.sound, "accuracy": acc,
                            "native": ref[k] if ref else None, "weak": weak})
                if weak and seg.sound in self.sound_tips and (weakest is None or gap > weakest[0]):
                    weakest = (gap, seg.letters or seg.sound, self._tip_at(segs, k), w["word"])
            w["sounds"] = out
            spans = syllables(segs, self.language)
            if spans:
                w["syllables"] = [{"text": "".join(s.letters for s in segs[a:b]), "start": a, "end": b,
                                   "weak": any(x["weak"] for x in out[a:b])} for a, b in spans]
        if weakest is None:
            return ""
        _, letters, tip, word = weakest
        return f"“{letters}” in {word.lower()}: {tip}"

    def _tip_at(self, segs: list[Any], k: int) -> str:
        """The tip for the sound at position k of a word: the firm or soft version where
        the language profile has both (Spanish d, b, g), otherwise the general tip."""
        sound = segs[k].sound
        pos = self._position_tips.get(sound)
        if not pos or "hard" not in pos or "soft" not in pos:
            return self.sound_tips[sound]
        hard = k == 0 or segs[k - 1].sound in pos.get("hard_after", [])
        return pos["hard"] if hard else pos["soft"]

    # --- syllable help ---------------------------------------------------------------
    def _spans(self, word: str) -> tuple[list[Any], list[tuple[int, int]]]:
        segs = segments(word, self.language) or []
        return segs, (syllables(segs, self.language) or []) if segs else []

    def word_pieces(self, word: str, weak: int) -> list[dict[str, Any]]:
        """The build-up for `word` from its weak syllable to the end, ending with the whole
        word: re, ve·re, ché·ve·re (or ché, ché·ve·re when the first syllable is weak).
        A one-syllable piece is scored only if the teacher's own clip of it scores well."""
        word = word.lower()
        segs, spans = self._spans(word)
        if len(spans) < 2:
            return []
        weak = max(0, min(int(weak), len(spans) - 1))
        text = lambda a, b: "".join(s.letters for s in segs[spans[a][0]:spans[b - 1][1]])
        pieces = [text(k, len(spans)) for k in range(weak, -1, -1)]
        if weak == 0:
            pieces = [text(0, 1), word]
        if len(pieces) > WORD_PIECES_MAX:
            pieces = pieces[: WORD_PIECES_MAX - 1] + [pieces[-1]]
        out = []
        for i, piece in enumerate(dict.fromkeys(pieces)):
            scored = self.word_pron is not None
            if scored and i == 0 and len(self._spans(piece)[1]) == 1:
                native = self._native_score(Target(piece, (), piece), self.word_pron)
                scored = bool(native) and native[0] >= WORD_SINGLE_MIN
            out.append({"es": piece, "scored": scored, "audio": self.voice.say(piece, role="teacher"),
                        "slow": self.voice.say(piece, role="teacher", slow=True)})
        return out

    def score_piece(self, audio: Audio, piece: str, word: str = "") -> PronScore | None:
        """Score one try at a build-up piece against the teacher's clip. Not rated; the
        score is kept in the session's results for the progress note."""
        piece, word = piece.strip().lower(), word.strip().lower()
        if not piece or len(piece) > 40 or not all(c.isalpha() for c in piece):
            raise ValueError(f"not a word: {piece!r}")
        pron = self._score(audio, Target(piece, (), piece), scorer=self.word_pron)
        if pron is not None:
            self.results.append({"kind": "word_try", "item_id": word if word.isalpha() else piece, "piece": piece,
                                 "final": False, "mixed": False, "pron": pron.overall, "native": pron.native,
                                 "close": pron.close})
            self._save()
        return pron

    def _word_tip(self, word: str, weak: int, sound: int | None = None) -> str:
        """The tip for the sound that's usually weak in that syllable (else its first
        consonant with a tip), for a hard word in a practice round."""
        segs, spans = self._spans(word)
        if not spans or weak >= len(spans):
            return ""
        a, b = spans[weak]
        if sound is not None and a <= sound < b and segs[sound].sound in self.sound_tips:
            return f"“{segs[sound].letters}” in {word}: {self._tip_at(segs, sound)}"
        for k in range(a, b):
            if segs[k].sound in self.sound_tips and not is_vowel(segs[k].sound):
                return f"“{segs[k].letters}” in {word}: {self._tip_at(segs, k)}"
        for k in range(a, b):
            if segs[k].sound in self.sound_tips:
                return f"“{segs[k].letters}” in {word}: {self._tip_at(segs, k)}"
        return ""

    def _native_score(self, target: Target, scorer: PronScorer | None = None) -> tuple[float, list[list[float]]] | None:
        key = target.expected
        scorer = scorer or self.pron
        if key not in self._native:
            clip = self.voice.say(target.audio_text, role="teacher")
            got = scorer(clip, target.expected) if scorer else None
            self._native[key] = (got[0], got[2]) if got else None
        return self._native[key]

    # --- the end-of-lesson conversation -----------------------------------------------
    def _chat_character(self) -> tuple[str, str, int]:
        """Who the learner talks to: the lesson dialogue's first other speaker (name,
        gender, voice variant)."""
        lesson = self.lesson
        conv = lesson.conversation
        if conv.get("name"):  # the lesson says who the tutor plays
            sp = conv.get("speaker", "")
            gender = conv.get("gender") or lesson.speakers.get(sp) or ""
            return conv["name"], gender, self._speaker_variant(sp) if sp else 2
        others = [ln.speaker for ln in lesson.dialogue if ln.speaker != lesson.learner_role]
        if not others:
            return CHAT_NAMES["female"], "female", 2
        sp = others[0]
        gender = lesson.speakers.get(sp) or ""
        m = re.search(rf"([A-ZÁÉÍÓÚÑ][\w]+) \({re.escape(sp)}\)", lesson.dialogue_setting or "")
        name = m.group(1) if m else CHAT_NAMES.get(gender, "Daniela")
        return name, gender, self._speaker_variant(sp)

    def _chat_context(self) -> dict[str, Any]:
        lesson = self.lesson
        setting = _setting_text(lesson.dialogue_setting) or "Two friends chatting."
        known = [f"{it.es} = {it.en}" for it in self.course.items_up_to(lesson.id)]
        return {"lesson_id": lesson.id, "lesson_title": lesson.title, "goals": list(lesson.goals),
                "setting": self._hide_name(setting), "character": self._chat["character"],
                "gender": self._chat["gender"], "role": lesson.conversation.get("role", ""),
                "steps": list(lesson.conversation.get("steps") or []), "known": known,
                "learner_gender": self.store.get_setting("learner_gender") or "",
                "min_turns": self._chat_min, "max_turns": self._chat_max}

    @property
    def _chat_max(self) -> int:
        _, most = turn_limits(self.lesson.unit, CHAT_TURNS_START, CHAT_TURNS_CAP)
        if self.practice_round:
            return min(PRACTICE_CHAT_TURNS, most)
        return REVIEW_CHAT_TURNS if self.lesson.review else most

    @property
    def _chat_min(self) -> int:
        if self.lesson.review and not self.practice_round:
            return CHAT_MIN_TURNS
        return turn_limits(self.lesson.unit, CHAT_TURNS_START, CHAT_TURNS_CAP)[0]

    @property
    def _text_limits(self) -> tuple[int, int]:
        return turn_limits(self.lesson.unit, TEXT_TURNS_START, TEXT_TURNS_CAP)

    def _chat_step(self) -> Step:
        if self.partner is None:
            self._queue.pop(0)  # no tutor (e.g. resumed without one): go on without it
            return self._build_step()
        if self._chat is None:
            name, gender, voice = self._chat_character()
            self._chat = {"character": name, "gender": gender, "voice": voice, "turns": [], "ended": False}
            try:
                o = self.partner.open(self._chat_context(), session_id=self.session_id)
            except TutorUnavailable as e:
                log.warning("conversation skipped: %s", e)
                self._chat = None
                self._queue.pop(0)
                return self._build_step()
            self._chat["task"] = o.task_en
            self._chat["turns"].append(self._them_turn(o))
        chat = self._chat
        last = chat["turns"][-1]
        you_turns = sum(1 for t in chat["turns"] if t["you"])
        step = Step(
            id=self._step_counter, kind="chat", item_id="chat", phase_title=PHASE_TITLES["chat"],
            notes=self._fill(_setting_text(self.lesson.dialogue_setting), english=True),
            es=self._fill(last["es"]), en=self._fill(last["en"], english=True),
            lines=[{"speaker": "You" if t["you"] else chat["character"], "es": self._fill(t["es"]),
                    "en": "" if t["you"] else self._fill(t["en"], english=True), "you": t["you"]}
                   for t in chat["turns"]],
            audio=[self._chat_audio(last["es"])],
            position=min(you_turns + 1, self._chat_max), total=self._chat_max,
            chat={"character": chat["character"], "task": self._fill(chat.get("task", ""), english=True),
                  "hint_en": self._fill(last.get("hint_en", ""), english=True),
                  "hint_es": self._fill(last.get("hint_es", "")), "new_word": last.get("new_word") or "",
                  "turn": you_turns, "max_turns": self._chat_max, "ended": chat["ended"],
                  "can_redo": len(chat["turns"]) >= 3},
        )
        self._shown_at = time.monotonic()
        return step

    @staticmethod
    def _them_turn(r: Any) -> dict[str, Any]:
        return {"you": False, "es": r.reply_es, "en": r.reply_en, "hint_en": r.hint_en, "hint_es": r.hint_es,
                "new_word": r.new_word, "understood": r.understood,
                "slip": r.slip.model_dump() if r.slip else None}

    def _chat_audio(self, text: str, slow: bool = False) -> Path:
        return self.voice.say(self._fill(text, audio=True), role="listening", slow=slow,
                              variant=self._chat["voice"])

    def chat_slow_audio(self) -> Path:
        """The character's last line again, slower."""
        if self.current.kind != "chat":
            raise ValueError("not in the conversation")
        return self._chat_audio(self._chat["turns"][-1]["es"], slow=True)

    def chat_answer(self, audio: Audio) -> tuple[Feedback, Step]:
        """The learner's spoken line in the conversation: transcribe it, get the
        character's reply. No marking; slips are kept for the takeaways."""
        self._undo = None
        if self.current.kind != "chat" or not self._chat or self._chat["ended"]:
            raise ValueError("not expecting a line in the conversation")
        heard = self.stt.transcribe(audio, language=self.language).text.strip()
        fb = Feedback(verdict="chat", heard=heard, expected="")
        if not _words(heard):
            fb.verdict, fb.retry, fb.note = "unclear", True, "I didn't catch that. Try again."
            return fb, self.current
        turns = self._chat["turns"] + [{"you": True, "es": self._hide_name(heard)}]
        try:
            r = self.partner.reply(self._chat_context(), turns, session_id=self.session_id)
        except TutorUnavailable as e:
            fb.verdict, fb.retry, fb.note = "unclear", True, str(e)
            return fb, self.current
        them = self._them_turn(r)
        noted = {_normal(t["slip"]["better"]) for t in turns if t.get("slip")}
        if them["slip"] and _normal(them["slip"]["better"]) in noted:
            them["slip"] = None  # already noted on an earlier line
        elif them["slip"]:
            them["slip"]["said"] = turns[-1]["es"]  # it's about the line just said
        turns.append(them)
        self._chat["turns"] = turns
        you_turns = sum(1 for t in turns if t["you"])
        self._chat["ended"] = (r.finished and you_turns >= self._chat_min) or you_turns >= self._chat_max
        self._step_counter += 1
        self.current = self._build_step()
        self._save()
        return fb, self.current

    def chat_redo(self) -> Step:
        """Take back the learner's last line (it was heard wrong) and the reply to it."""
        turns = (self._chat or {}).get("turns", [])
        if self.current.kind != "chat" or len(turns) < 3 or not turns[-2]["you"]:
            raise ValueError("nothing to take back")
        del turns[-2:]
        self._chat["ended"] = False
        self._step_counter += 1
        self.current = self._build_step()
        self._save()
        return self.current

    def _end_chat(self) -> Step:
        """After the last line: the wrap-up (well done + takeaways to say again)."""
        chat = self._chat
        slips = [t["slip"] for t in chat["turns"] if t.get("slip")]
        try:
            w = self.partner.wrap_up(self._chat_context(), chat["turns"], slips, session_id=self.session_id)
            chat["well_done"] = w.well_done
            chat["takeaways"] = [t.model_dump() for t in w.takeaways[:3]]
        except TutorUnavailable as e:  # fall back on the slips noted during the conversation
            log.warning("conversation wrap-up failed: %s", e)
            chat["well_done"] = ""
            chat["takeaways"] = [{**s, "en": ""} for s in slips[:3]]
        chat["takeaways"] = [t for t in chat["takeaways"] if _words(t.get("better", ""))]
        self.results.append({"kind": "chat", "item_id": "chat", "final": True, "mixed": False,
                             "turns": sum(1 for t in chat["turns"] if t["you"])})
        self._queue.pop(0)
        self._queue[0:0] = [("fix", str(n)) for n in range(len(chat["takeaways"]))]
        self.current = self._next_step()
        self._save()
        return self.current

    # --- the texting exercise ------------------------------------------------------------
    def _text_context(self) -> dict[str, Any]:
        ctx = self._chat_context() if self._chat else None
        if ctx is None:
            lesson = self.lesson
            ctx = {"lesson_id": lesson.id, "lesson_title": lesson.title, "goals": list(lesson.goals),
                   "setting": self._hide_name(_setting_text(lesson.dialogue_setting) or "Two friends chatting."),
                   "role": lesson.conversation.get("role", ""),
                   "known": [f"{it.es} = {it.en}" for it in self.course.items_up_to(lesson.id)],
                   "learner_gender": self.store.get_setting("learner_gender") or ""}
        ctx = {k: v for k, v in ctx.items() if k not in ("steps",)}
        ctx["min_turns"], ctx["max_turns"] = self._text_limits
        ctx.update(character=self._texting["character"], gender=self._texting["gender"],
                   forms_known=self._texting["forms_known"], forms_new=self._texting["forms_new"],
                   task=self._texting.get("task", ""))
        return ctx

    def _text_step(self) -> Step:
        if self.texter is None:
            self._queue.pop(0)  # no tutor: go on without it
            return self._build_step()
        if self._texting is None:
            name, gender, variant = self._chat_character()
            known_text = " ".join(it.es for it in self.course.items_up_to(self.lesson.id))
            seen = set(json.loads(self.store.get_setting(FORMS_SEEN) or "[]"))
            allowed = allowed_forms(self.texter.forms, known_text)
            self._texting = {"character": name, "gender": gender, "variant": variant, "messages": [], "ended": False,
                          "forms_known": [f for f in allowed if f["short"] in seen],
                          "forms_new": [f for f in allowed if f["short"] not in seen][:NEW_FORMS],
                          "voice": self.lesson.id >= self.texter.voice_from}
            try:
                o = self.texter.open(self._text_context(), session_id=self.session_id)
            except TutorUnavailable as e:
                log.warning("texting skipped: %s", e)
                self._texting = None
                self._queue.pop(0)
                return self._build_step()
            self._texting["task"] = o.task_en
            self._texting["messages"].append(self._them_message(o))
        t = self._texting
        msgs = t["messages"]
        replies = sum(1 for m in msgs if m["you"])
        new = {f["short"] for f in t["forms_new"]}
        lines, audio = [], []
        for i, m in enumerate(msgs):
            line = {"speaker": "You" if m["you"] else t["character"], "you": m["you"],
                    "es": self._fill(m["text"]), "en": "" if m["you"] else self._fill(m.get("en", ""), english=True),
                    "full": self._fill(m.get("full", "")), "better": self._fill(m.get("better") or ""),
                    "why": self._fill(m.get("why") or "", english=True),
                    "forms": [{**f, "new": f["short"] in new} for f in forms_in(m["text"], self.texter.forms)]
                    if not m["you"] else [],
                    "voice": -1}
            if m.get("voice"):
                line["voice"] = len(audio)
                line["answered"] = any(x["you"] for x in msgs[i + 1:])  # text shown once replied to
                audio.append(self.voice.say(self._fill(m["full"], audio=True), role="listening",
                                            variant=t.get("variant", 2)))
            lines.append(line)
        last = msgs[-1]
        step = Step(
            id=self._step_counter, kind="text", item_id="text", phase_title=PHASE_TITLES["text"],
            es=self._fill(last["text"]), en=self._fill(last.get("en", ""), english=True),
            lines=lines, audio=audio, prompt_audio=False,
            position=min(replies + 1, self._text_limits[1]), total=self._text_limits[1],
            chat={"character": t["character"], "task": self._fill(t.get("task", ""), english=True),
                  "hint_en": self._fill(last.get("hint_en", ""), english=True),
                  "hint_es": self._fill(last.get("hint_es", "")),
                  "turn": replies, "max_turns": self._text_limits[1], "ended": t["ended"]},
        )
        self._shown_at = time.monotonic()
        return step

    def _them_message(self, r: Any) -> dict[str, Any]:
        them = sum(1 for m in (self._texting or {}).get("messages", []) if not m["you"])
        return {"you": False, "text": r.text, "full": r.full, "en": r.en, "hint_en": r.hint_en,
                "hint_es": r.hint_es, "voice": bool(self._texting and self._texting.get("voice") and them == 1)}

    def text_answer(self, text: str) -> Step:
        """The learner's typed message: the character replies; a real mistake gets a
        "Better:" version on the learner's message. Not rated."""
        self._undo = None
        if self.current.kind != "text" or not self._texting or self._texting["ended"]:
            raise ValueError("not expecting a message")
        text = " ".join(text.split())[:300]
        if not _words(text):
            raise ValueError("Type a message first.")
        msgs = self._texting["messages"] + [{"you": True, "text": self._hide_name(text)}]
        r = self.texter.reply(self._text_context(), msgs, session_id=self.session_id)  # TutorUnavailable: caller
        if r.better and _normal(r.better) != _normal(text):
            msgs[-1]["better"], msgs[-1]["why"] = r.better, r.why or ""
        msgs.append(self._them_message(r))
        self._texting["messages"] = msgs
        replies = sum(1 for m in msgs if m["you"])
        fewest, most = self._text_limits
        self._texting["ended"] = (r.finished and replies >= fewest) or replies >= most
        self._step_counter += 1
        self.current = self._build_step()
        self._save()
        return self.current

    def _end_text(self) -> Step:
        t = self._texting
        mine = [m for m in t["messages"] if m["you"]]
        used = {f["short"] for m in t["messages"] if not m["you"] for f in forms_in(m["text"], self.texter.forms)} \
            if self.texter else set()
        seen = set(json.loads(self.store.get_setting(FORMS_SEEN) or "[]"))
        self.store.set_setting(FORMS_SEEN, json.dumps(sorted(seen | used)))
        self.results.append({"kind": "text", "item_id": "text", "final": True, "mixed": False,
                             "replies": len(mine), "corrected": [[m["text"], m["better"]] for m in mine if m.get("better")],
                             "forms_new": sorted(used & {f["short"] for f in t["forms_new"]})})
        self._queue.pop(0)
        self.current = self._next_step()
        self._save()
        return self.current

    def _fix_step(self, n: int) -> Step:
        chat = self._chat
        t = chat["takeaways"][n]
        step = Step(id=self._step_counter, kind="fix", item_id=f"fix:{n}", phase_title=PHASE_TITLES["fix"],
                    es=self._fill(t["better"]), en=self._fill(t.get("en", ""), english=True),
                    notes=self._fill(t.get("why", ""), english=True),
                    audio=[self.voice.say(self._fill(t["better"], audio=True), role="teacher")],
                    position=n + 1, total=len(chat["takeaways"]),
                    chat={"said": self._fill(t.get("said", "")),
                          "well_done": self._fill(chat.get("well_done", ""), english=True) if n == 0 else ""})
        self._shown_at = time.monotonic()
        return step

    # --- context for the LLM tutor ---------------------------------------------------
    def tutor_context(self, card: dict[str, Any] | None = None) -> dict[str, Any]:
        """What the tutor should know when the learner asks a question. `card` is the
        step on screen when it differs from the current one (after an answer, the app
        still shows the card answered: kind, item_id, es, en). The learner's name is
        left as {name}, so it isn't sent anywhere."""
        lesson, step = self.lesson, self.current
        if card:
            step = Step(id=0, kind=str(card.get("kind", "")), item_id=str(card.get("item_id", "")),
                        es=str(card.get("es", ""))[:300], en=str(card.get("en", ""))[:300])
        what = {"hear": "listening check: what does it mean?", "read": "reading check: what does it mean?",
                "recall": "say it from the English", "mix": "say it from the English", "type": "type it from the English",
                "say": "repeat after the teacher", "listen": "listening to a new phrase",
                "speech": "natural-speed listening", "dialogue": "the lesson's conversation",
                "turn": "their line in the conversation", "text": "a text chat (typing, WhatsApp style)", "intro": "lesson start", "done": "lesson finished",
                "chat": "the end-of-lesson conversation with the tutor", "drill": "a short sound drill", "fix": "saying a conversation takeaway better",
                "situation": "review: say something that fits a scene described in English",
                "swap": "review: saying another speaker's line in the conversation",
                "build": "make your own sentence: say a known frame with one word changed", "cando": "review: rating the unit's can-do statements",
                "pattern": "a 'who?' table: one verb's forms by person (I, you, he/she, we, they)",
                "who": "listening: who is the sentence about? only the verb form tells",
                "person": "change the person: say a sentence for someone other than in the one they know"}
        es, en, notes = step.es, step.en, step.notes
        if (step.kind in RATED_KINDS or step.kind in ("listen", "say", "drill")) and step.item_id in self.course.items:
            item = self._item(step.item_id)
            es, en, notes = item.es, item.en, item.notes
        elif step.kind == "intro":
            es, en = "", lesson.title
        missed = sorted({self._item(r["item_id"]).es for r in self.results
                         if r["kind"] in RATED_KINDS and r.get("correct") is False})
        return {
            "lesson_id": lesson.id,
            "lesson_title": lesson.title,
            "goals": list(lesson.goals),
            "step": {"what": what.get(step.kind, step.kind), "es": self._hide_name(es), "en": self._hide_name(en),
                     "notes": notes},
            "missed": missed,
            "known": [f"{it.es} = {it.en}" for it in self.course.items_up_to(lesson.id)],
        }

    def _hide_name(self, text: str) -> str:
        return re.sub(rf"\b{re.escape(self.name)}\b", "{name}", text) if self.name else text

    # --- end ----------------------------------------------------------------------
    def _finish(self) -> Step:
        recall = [r for r in self.results if r["kind"] in RECALL_KINDS]
        items = {r["item_id"] for r in recall}
        # "First try" is judged in the mixed round (the harder, spaced recall); items
        # without a mixed-round result fall back to their first recall.
        first_result: dict[str, dict[str, Any]] = {}
        for r in [r for r in recall if r["kind"] == "mix"] + recall:
            first_result.setdefault(r["item_id"], r)
        first_try = {i for i, r in first_result.items() if r.get("first_try")}
        missed = sorted({r["item_id"] for r in recall if not r.get("correct")})
        said = [r for r in self.results if r["kind"] == "say"]
        heard: dict[str, bool] = {}
        for r in self.results:
            if r["kind"] == "hear":
                heard.setdefault(r["item_id"], bool(r.get("first_try")))
        summary = {
            "lesson_id": self.lesson.id,
            "title": self.lesson.title,
            "new_items": len(self.lesson.new_items),
            "recalled": len(items),
            "first_try": len(first_try),
            "practise_more": [self._text(self._item(i).es) for i in missed],
            "said_correctly": sum(1 for r in said if r.get("correct")),
            "said_total": len(said),
            "understood": sum(heard.values()),
            "heard_total": len(heard),
            "culture_note": self.lesson.culture_note,
            "speech_ok": sum(1 for r in self.results if r["kind"] == "speech" and r.get("first_try")),
            "speech_total": sum(1 for r in self.results if r["kind"] == "speech"),
            "turns_ok": sum(1 for r in self.results if r["kind"] == "turn" and r.get("first_try")),
            "turns_total": sum(1 for r in self.results if r["kind"] == "turn"),
            "typed_ok": sum(1 for r in self.results if r["kind"] == "type" and r.get("first_try")),
            "typed_total": len({r["item_id"] for r in self.results if r["kind"] == "type"}),
            "read_ok": sum(1 for r in self.results if r["kind"] == "read" and r.get("first_try")),
            "read_total": len({r["item_id"] for r in self.results if r["kind"] == "read"}),
            "undos": sum(1 for r in self.results if r["kind"] == "undo"),
            "chat_turns": sum(1 for t in (self._chat or {}).get("turns", []) if t["you"]),
            "text_replies": sum(1 for m in (self._texting or {}).get("messages", []) if m["you"]),
            "text_corrected": sum(1 for m in (self._texting or {}).get("messages", []) if m["you"] and m.get("better")),
            "well_done": (self._chat or {}).get("well_done", ""),
            "fix_ok": sum(1 for r in self.results if r["kind"] == "fix" and r.get("first_try")),
            "fix_total": sum(1 for r in self.results if r["kind"] == "fix"),
            "situations_ok": sum(1 for r in self.results if r["kind"] == "situation" and r.get("correct")),
            "situations_total": sum(1 for r in self.results if r["kind"] == "situation"),
            "swap_ok": sum(1 for r in self.results if r["kind"] == "swap" and r.get("first_try")),
            "swap_total": sum(1 for r in self.results if r["kind"] == "swap"),
            "can_do": next((r["ratings"] for r in self.results if r["kind"] == "cando"), None),
            "build_ok": sum(1 for r in self.results if r["kind"] == "build" and r.get("first_try")),
            "build_total": sum(1 for r in self.results if r["kind"] == "build"),
            "who_ok": sum(1 for r in self.results if r["kind"] == "who" and r.get("first_try")),
            "who_total": sum(1 for r in self.results if r["kind"] == "who"),
            "person_ok": sum(1 for r in self.results if r["kind"] == "person" and r.get("first_try")),
            "person_total": sum(1 for r in self.results if r["kind"] == "person"),
            "practice": bool(self.practice_round),
            "sounds": bool(self.sounds),
            "shown_as": SHOWN_AS if self.sounds else self.lesson.id,
        }
        if not self.finished:
            self.finished = True
            self.store.end_session(self.session_id, summary=json.dumps(summary))
            if not self.practice_round:
                self.store.complete_lesson(self.lesson.id)
        return Step(id=self._step_counter, kind="done", summary=summary, phase_title="Done")


def _form_card(course: Course, kind: str, key: str) -> Any:
    """A who-is-it or change-the-person card by key "lesson.n", or None if there's none."""
    lid, _, n = key.partition(".")
    lesson = course.lessons.get(int(lid)) if lid.isdigit() else None
    cards = (lesson.who_cards if kind == "who" else lesson.person_cards) if lesson else []
    return cards[int(n)] if n.isdigit() and int(n) < len(cards) else None


def _without_name_note(setting: str | None) -> str:
    """A dialogue's setting without the script's "({name} = ...)" note (speaker letters stay)."""
    return re.sub(r"\s*\(\{name\}[^)]*\)", "", setting or "").strip()


def _setting_text(setting: str | None) -> str:
    """A dialogue's setting without the script's notes: "({name} = ...)" and speaker letters "(A)"."""
    return re.sub(r"\s*\([A-Z]\)", "", _without_name_note(setting)).strip()


# Coarse sound classes for spotting sound-alikes: letters speech recognition often swaps.
def turn_limits(unit: int, start: tuple[int, int], cap: int) -> tuple[int, int]:
    """(fewest, most) learner turns for a conversation or text chat in this unit: `start`
    until TURNS_GROW_FROM_UNIT, then one more each unit, the most up to `cap`."""
    grow = max(0, unit - TURNS_GROW_FROM_UNIT + 1)
    fewest, most = start
    most2 = min(cap, most + grow)
    return min(most2, fewest + (most2 - most)), most2


def _one_alternative(target: Target, heard: str) -> Target:
    """For "chamo / chama", the form the learner said (closest to what was heard), so
    pronunciation is scored against one word, and so is the teacher's clip."""
    alts = [a.strip() for a in target.expected.split(" / ") if a.strip()]
    if len(alts) < 2:
        return target
    # Compare each form with every run of heard words of its length: heard may hold two
    # transcripts ("Esposa. Esposa."), and against that whole string esposo and esposa
    # tie, so the first form won and "esposa" was scored as "esposo" (lesson 13).
    said = _normal(heard).split()

    def fit(alt: str) -> float:
        want = _normal(alt)
        n = max(1, len(want.split()))
        runs = [" ".join(said[i:i + n]) for i in range(max(1, len(said) - n + 1))]
        return max(difflib.SequenceMatcher(None, run, want).ratio() for run in runs)

    best = max(alts, key=fit)
    return Target(best, (), best, target.item)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", text)


def _normal(text: str) -> str:
    return " ".join(w.lower() for w in _words(text))


def _first_letters(text: str) -> str:
    """The first letters of a phrase, as a hint: "adiós" -> "a", "hasta luego" -> "has"."""
    word = text.lstrip("¡¿").split(" ")[0]
    return word[:1] if len(word) <= 4 else word[:3]


# What to tell the learner for each note code a checker can return.
CHECK_NOTES = {
    "accents": "Correct! With accents it's written: {form}",
    "enye": "Correct! It's written with ñ: {form}",
}


def _check_note(result: CheckResult) -> str:
    return CHECK_NOTES[result.note].format(form=result.matched) if result.note else ""


def _retry_note(verdict: Verdict, differing: list[str]) -> str:
    if verdict is Verdict.NEAR_MISS and differing:
        return f"Almost! Check: {', '.join(differing)}. Try again."
    if verdict is Verdict.NEAR_MISS:
        return "Almost! Try again."
    return "Not quite. Try again."
