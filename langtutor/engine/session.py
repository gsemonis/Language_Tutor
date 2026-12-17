"""One lesson, run as a sequence of steps (no LLM yet).

The session hands the UI one step at a time; the UI shows it and sends back either
"next" (listen steps) or a spoken answer. Phases in this first version:

  listen   each new item played in three rotating voices, with text and meaning
  say      hear the teacher, repeat; checked and pronunciation-scored (not rated)
  recall   English shown, say the Spanish (produce facet, FSRS-rated), mixed with due
           produce cards from earlier lessons. A missed card comes back later in the
           session until it is recalled once (successive relearning).
  done     summary; lesson marked complete

Connected speech, typing/texting, the dialogue and the LLM tutor come later
(docs/engine_design.md, section 4).

Speech engines are passed in, so tests run with fakes and no GPU or network.
"""

from __future__ import annotations

import json
import logging
import random
import time
from datetime import datetime
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

from langtutor.engine.checking import Verdict
from langtutor.engine.course import Course, Item, personalise
from langtutor.engine.listening import hear_and_check
from langtutor.engine.rating import Attempt, pron_close_to_native
from langtutor.engine.scheduler import ReviewScheduler
from langtutor.engine.store import Store
from langtutor.speech.base import Audio, SpeechToText

log = logging.getLogger(__name__)

LISTEN_VOICES = 3  # each new item heard in this many voices
MAX_TRIES = 2  # answers per step before the answer is shown
MAX_RELEARN = 3  # times a missed recall card comes back in one session
RELEARN_GAP = 3  # steps before a missed card comes back


class Voice(Protocol):
    def say(self, text: str, role: str = "teacher", slow: bool = False, variant: int = 0) -> Path: ...


@dataclass
class PronScore:
    overall: float  # learner's pronunciation score, 0-100
    native: float | None  # same text spoken by the teacher voice, for comparison
    close: bool | None  # close enough to native (feeds Easy, later)
    words: list[dict[str, Any]]  # [{word, accuracy, error}]


# Scores an answer: (audio, reference text) -> (overall, per-word [{word, accuracy, error}],
# per-word per-sound accuracies). None when pronunciation scoring isn't available.
PronScorer = Callable[[Audio, str], "tuple[float, list[dict[str, Any]], list[list[float]]] | None"]


@dataclass
class Step:
    id: int
    kind: str  # listen | say | recall | done
    item_id: str = ""
    es: str = ""
    en: str = ""
    notes: str = ""
    audio: list[Path] = field(default_factory=list)  # clips to play (listen: one per voice)
    prompt_audio: bool = True  # play the audio before the learner answers
    position: int = 0  # 1-based, for "3 of 12"
    total: int = 0
    phase_title: str = ""
    summary: dict[str, Any] | None = None


@dataclass
class Feedback:
    verdict: str  # correct | near_miss | wrong | unclear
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


PHASE_TITLES = {
    "listen": "Listen",
    "say": "Say it",
    "recall": "Remember it",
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
    ) -> None:
        self.course = course
        self.lesson = course.lessons[lesson_id]
        self.store = store
        self.scheduler = ReviewScheduler(store)
        self.stt = stt
        self.voice = voice
        self.pron = pron
        self.language = language
        self.rng = rng or random.Random()
        self.name = store.get_setting("learner_name")
        self.session_id = store.start_session(lesson_id)
        self.started = datetime.now()

        self._native: dict[str, tuple[float, list[list[float]]] | None] = {}
        self._queue: list[tuple[str, str]] = self._plan()  # (kind, item_id)
        self._relearns: dict[str, int] = {}
        self._tries = 0
        self._hint_used = False
        self._shown_at = time.monotonic()
        self._step_counter = 0
        self.results: list[dict[str, Any]] = []
        self.finished = False
        self.current: Step = self._next_step()

    # --- plan ---------------------------------------------------------------------
    def _plan(self) -> list[tuple[str, str]]:
        new = [it.id for it in self.lesson.new_items]
        for item_id in new:
            self.scheduler.introduce(item_id)
        known = set(self.course.items)
        due = [
            d.item_id
            for d in self.scheduler.due()
            if d.facet == "produce" and d.item_id in known and d.item_id not in new
        ]
        recall = new + due
        self.rng.shuffle(recall)
        return [("listen", i) for i in new] + [("say", i) for i in new] + [("recall", i) for i in recall]

    def _item(self, item_id: str) -> Item:
        return self.course.item(item_id)

    def _text(self, text: str) -> str:
        return personalise(text, self.name)

    def _audio_text(self, item: Item) -> str:
        return self._text(item.say or item.es)

    # --- steps --------------------------------------------------------------------
    def _next_step(self) -> Step:
        self._tries = 0
        self._hint_used = False
        self._step_counter += 1
        if not self._queue:
            return self._finish()
        kind, item_id = self._queue[0]
        item = self._item(item_id)
        same_kind = [k for k, _ in self._queue if k == kind]
        done_kind = sum(1 for r in self.results if r["kind"] == kind and r["final"])
        if kind == "listen":
            audio = [
                self.voice.say(self._audio_text(item), role="listening", variant=self._variant(item, v))
                for v in range(LISTEN_VOICES)
            ]
        else:
            audio = [self.voice.say(self._audio_text(item), role="teacher")]
        step = Step(
            id=self._step_counter,
            kind=kind,
            item_id=item.id,
            es=self._text(item.es),
            en=item.en,
            notes=item.notes,
            audio=audio,
            prompt_audio=kind != "recall",
            position=done_kind + 1,
            total=done_kind + len(same_kind),
            phase_title=PHASE_TITLES[kind],
        )
        self._shown_at = time.monotonic()
        return step

    def _variant(self, item: Item, v: int) -> int:
        # The first voice in the pool (the teacher) first, then two more from the pool,
        # moving along it item by item so the lesson covers many speakers.
        if v == 0:
            return 0
        index = [it.id for it in self.lesson.new_items].index(item.id)
        return 1 + index * (LISTEN_VOICES - 1) + (v - 1)

    def advance(self) -> Step:
        """Move past a listen step."""
        if self.current.kind != "listen":
            raise ValueError(f"step {self.current.kind!r} needs an answer, not advance()")
        self.results.append({"kind": "listen", "item_id": self.current.item_id, "final": True})
        self._queue.pop(0)
        self.current = self._next_step()
        return self.current

    def skip(self) -> Step:
        """Give up on the current step (counts as not remembered for recall)."""
        if self.current.kind == "recall":
            self._rate(correct=False, revealed=True, heard="", verdict="skipped")
            self._requeue()
        elif self.current.kind != "done":
            self.results.append({"kind": self.current.kind, "item_id": self.current.item_id, "final": True, "correct": False})
        if self._queue:
            self._queue.pop(0)
        self.current = self._next_step()
        return self.current

    # --- answers ------------------------------------------------------------------
    def answer(self, audio: Audio, latency_ms: int | None = None) -> tuple[Feedback, Step]:
        """Check a spoken answer to the current say/recall step.

        Returns feedback and the step to show next (the same step on a retry).
        """
        step = self.current
        if step.kind not in ("say", "recall"):
            raise ValueError(f"step {step.kind!r} takes no answer")
        item = self._item(step.item_id)
        expected = self._text(item.es)
        if latency_ms is None:
            latency_ms = int((time.monotonic() - self._shown_at) * 1000)

        heard = hear_and_check(self.stt, audio, expected, accept=item.accept, language=self.language)
        result = heard.result
        fb = Feedback(
            verdict=result.verdict.value,
            heard=heard.transcript.text,
            expected=expected,
            note=result.note,
            differing=result.differing,
        )
        if result.verdict is Verdict.UNCLEAR:
            fb.retry = True
            fb.note = fb.note or "I didn't catch that. Try again."
            return fb, step

        self._tries += 1
        if result.verdict in (Verdict.CORRECT, Verdict.NEAR_MISS):
            fb.pron = self._score(audio, item)

        if result.correct:
            if step.kind == "recall":
                fb.rating = self._rate(True, heard=fb.heard, verdict=fb.verdict, latency_ms=latency_ms, pron=fb.pron)
            else:
                self._log_say(item, fb)
            self._queue.pop(0)
            self.current = self._next_step()
            return fb, self.current

        if self._tries < MAX_TRIES:
            fb.retry = True
            self._hint_used = self._hint_used or bool(result.differing)
            fb.note = fb.note or _retry_note(result.verdict, result.differing)
            return fb, step

        fb.revealed = True
        if step.kind == "recall":
            fb.rating = self._rate(False, revealed=True, heard=fb.heard, verdict=fb.verdict, latency_ms=latency_ms)
            self._requeue()
        else:
            self._log_say(item, fb)
        self._queue.pop(0)
        self.current = self._next_step()
        return fb, self.current

    def _requeue(self) -> None:
        item_id = self.current.item_id
        n = self._relearns.get(item_id, 0)
        if n < MAX_RELEARN:
            self._relearns[item_id] = n + 1
            self._queue.insert(min(len(self._queue), 1 + RELEARN_GAP), ("recall", item_id))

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
            spoken=True,
            pron_close=pron.close if pron else None,
        )
        outcome = self.scheduler.review(
            step.item_id,
            "produce",
            attempt,
            session_id=self.session_id,
            phase="recall",
            prompt=step.en,
            expected=step.es,
            response=heard,
            verdict=verdict,
            pron=asdict(pron) if pron else None,
        )
        rating = outcome.rating.name.lower()
        self.results.append(
            {"kind": "recall", "item_id": step.item_id, "final": correct or self._relearns.get(step.item_id, 0) >= MAX_RELEARN,
             "correct": correct, "first_try": correct and self._tries == 1, "rating": rating}
        )
        return rating

    def _log_say(self, item: Item, fb: Feedback) -> None:
        self.results.append(
            {"kind": "say", "item_id": item.id, "final": True, "correct": fb.verdict == "correct",
             "pron": fb.pron.overall if fb.pron else None, "native": fb.pron.native if fb.pron else None}
        )

    # --- pronunciation ------------------------------------------------------------
    def _score(self, audio: Audio, item: Item) -> PronScore | None:
        if self.pron is None:
            return None
        text = self._text(item.es)
        try:
            got = self.pron(audio, text)
            if got is None:
                return None
            native = self._native_score(item)
        except Exception as e:  # scoring is a bonus; never break the lesson over it
            log.warning("pronunciation scoring failed for %r: %s", text, e)
            return None
        overall, words, sounds = got
        close = pron_close_to_native(overall, native[0], sounds, native[1]) if native else None
        return PronScore(overall, native[0] if native else None, close, words)

    def _native_score(self, item: Item) -> tuple[float, list[list[float]]] | None:
        if item.id not in self._native:
            clip = self.voice.say(self._audio_text(item), role="teacher")
            got = self.pron(clip, self._text(item.es)) if self.pron else None
            self._native[item.id] = (got[0], got[2]) if got else None
        return self._native[item.id]

    # --- end ----------------------------------------------------------------------
    def _finish(self) -> Step:
        recall = [r for r in self.results if r["kind"] == "recall"]
        items = {r["item_id"] for r in recall}
        first_result: dict[str, dict[str, Any]] = {}
        for r in recall:
            first_result.setdefault(r["item_id"], r)
        first_try = {i for i, r in first_result.items() if r.get("first_try")}
        missed = sorted({r["item_id"] for r in recall if not r.get("correct")})
        said = [r for r in self.results if r["kind"] == "say"]
        summary = {
            "lesson_id": self.lesson.id,
            "title": self.lesson.title,
            "new_items": len(self.lesson.new_items),
            "recalled": len(items),
            "first_try": len(first_try),
            "practise_more": [self._text(self._item(i).es) for i in missed],
            "said_correctly": sum(1 for r in said if r.get("correct")),
            "said_total": len(said),
        }
        if not self.finished:
            self.finished = True
            self.store.end_session(self.session_id, summary=json.dumps(summary))
            self.store.complete_lesson(self.lesson.id)
        return Step(id=self._step_counter, kind="done", summary=summary, phase_title="Done")


def _retry_note(verdict: Verdict, differing: list[str]) -> str:
    if verdict is Verdict.NEAR_MISS and differing:
        return f"Almost! Check: {', '.join(differing)}. Try again."
    if verdict is Verdict.NEAR_MISS:
        return "Almost! Try again."
    return "Not quite. Try again."
