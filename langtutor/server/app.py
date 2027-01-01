"""Web server: runs lessons for the browser app (web/).

Single learner, self-hosted. The browser records answers and uploads them; this server
transcribes (Whisper on the GPU), checks, scores pronunciation (Azure) and keeps the
schedule (SQLite). Engine calls run one at a time behind a lock.

Run:  python -m langtutor.server            (http://127.0.0.1:8000)
LANGTUTOR_DB=path and LANGTUTOR_RECORDINGS=dir pick another progress database and
recordings folder (e.g. for testing).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from langtutor.engine.course import load_course, personalise
from langtutor.engine.sounds import SHOWN_AS as SOUNDS_SHOWN_AS, SOUNDS_LESSON, available as sounds_available
from langtutor.engine.forms import table as form_table
from langtutor.engine.session import PATTERNS_SEEN, PRACTICE_LESSON, LessonSession, Step, hard_words, practice_spec
from langtutor.engine.store import Store
from langtutor.profile import load_profile
from langtutor.speech import Speaker, make_stt
from langtutor.tutor.ask import ask as tutor_ask
from langtutor.tutor.chat import ChatPartner
from langtutor.tutor.texting import TextPartner
from langtutor.tutor.notes import NoteWriter
from langtutor import recordings
from langtutor.engine.progress import form_candidates, lesson_stats, review_candidates, unit_stats
from langtutor.tutor.llm import LLM, TutorUnavailable

log = logging.getLogger("langtutor.server")

PROFILE = "es-VE"
REPORTS = Path(os.environ.get("LANGTUTOR_REPORTS", "data/reports"))  # review reports, git-ignored
RECORDINGS = Path(os.environ.get("LANGTUTOR_RECORDINGS", "output/recordings/web"))
PRON_CACHE = Path("cache/pron_ref")
WEB_DIST = Path("web/dist")
# Azure's free tier throttles bursts of scoring calls (seen as HTTP 401 after ~10 quick
# calls). Space calls out and retry once; a failed score never blocks the lesson.
AZURE_MIN_GAP_S = 1.0
AZURE_RETRY_AFTER_S = 2.5
PREWARM_GAP_S = 3.0  # background scoring of teacher clips during the listen phase


def to_16k_wav(src: Path, dst: Path) -> Path:
    """Any audio (browser webm/ogg, 24 kHz TTS wav) -> 16 kHz mono 16-bit wav."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(dst)],
        check=True,
    )
    return dst


class Tutor:
    """Everything the server holds: engines, course, store, the open session."""

    def __init__(self) -> None:
        self.profile = load_profile(PROFILE)
        self.course = load_course(self.profile.course)
        self.store = Store(os.environ.get("LANGTUTOR_DB", "data/langtutor.db"))
        self.speaker = Speaker(self.profile)
        self.stt = None  # loaded at startup (takes a few seconds, uses the GPU)
        self.pron = self._make_pron()
        load_dotenv()  # ANTHROPIC_API_KEY for the LLM tutor
        self.llm = LLM(self.store)
        self.partner = ChatPartner(self.llm, language=self.profile.name, instruction=self.instruction,
                                   dialect=self.profile.tutor.get("dialect", ""))
        self.texter = TextPartner(self.llm, language=self.profile.name, instruction=self.instruction,
                                  dialect=self.profile.tutor.get("dialect", ""),
                                  forms=self.profile.texting.get("short_forms") or [],
                                  voice_from=int(self.profile.texting.get("voice_notes_from_lesson", 10**6)))
        self.notes = NoteWriter(self.llm, language=self.profile.name, instruction=self.instruction,
                                dialect=self.profile.tutor.get("dialect", ""),
                                sounds=list((self.profile.pronunciation.get("tips") or {}).keys()))
        self.lock = threading.Lock()
        self.sessions: dict[int, LessonSession] = {}
        self.audio: dict[str, Path] = {}  # audio id -> file, for /api/audio

    @property
    def instruction(self) -> str:
        lang = self.profile.instruction_language
        return "English" if lang == "en" else lang

    def load_stt(self) -> None:
        self.stt = make_stt(self.profile)

    def warm_up(self) -> None:
        """Run speech recognition and pronunciation scoring once at startup, so the
        learner's first answer isn't the slow one (GPU kernels load on first use, about a
        second; the first Azure call sets up its connection)."""
        t = time.monotonic()
        try:
            clip = self.speaker.say("Hola, ¿qué más?", role="teacher")
            wav = to_16k_wav(clip, RECORDINGS / "warmup.wav")
            self.stt.transcribe(wav, language=self.profile.language)
            self.stt.transcribe(wav, language=self.profile.language, hint="hola")
            if self.pron is not None:
                self.pron(wav, "Hola, ¿qué más?")
            wav.unlink(missing_ok=True)
            log.info("Warmed up in %.1fs", time.monotonic() - t)
        except Exception as e:  # never block startup over it
            log.warning("warm-up failed: %s", e)

    def _make_pron(self):
        from langtutor.speech.azure_pronunciation import AzurePronunciation

        azure = AzurePronunciation()
        if not azure.available():
            log.warning("Azure Speech key not set: pronunciation scoring is off")
            return None
        locale = self.profile.pronunciation.get("locale", "es-MX")
        pace = threading.Lock()
        last = [0.0]

        def assess(audio: Path, text: str):
            with pace:
                wait = AZURE_MIN_GAP_S - (time.monotonic() - last[0])
                if wait > 0:
                    time.sleep(wait)
                try:
                    return azure.assess(audio, text, locale=locale)
                except Exception as e:
                    if "HTTP 401" not in str(e) and "HTTP 429" not in str(e):
                        raise
                    log.info("Azure throttled; retrying in %.1fs", AZURE_RETRY_AFTER_S)
                    time.sleep(AZURE_RETRY_AFTER_S)
                    return azure.assess(audio, text, locale=locale)
                finally:
                    last[0] = time.monotonic()

        def score(audio, text: str):
            audio = Path(audio)
            cache = None
            if audio.is_relative_to(self.speaker.cache_dir):  # teacher clip: score once, keep it
                key = hashlib.sha1(f"{audio}|{text}".encode()).hexdigest()[:16]
                cache = PRON_CACHE / f"{key}.json"
                if cache.exists():
                    return tuple(json.loads(cache.read_text()))
                audio = to_16k_wav(audio, PRON_CACHE / f"{key}.wav")
            r = assess(audio, text)
            words = [{"word": w.word, "accuracy": w.accuracy, "error": w.error_type} for w in r.words]
            sounds = [[p.accuracy for p in w.phonemes] for w in r.words]
            out = (r.pronunciation, words, sounds)
            if cache:
                cache.write_text(json.dumps(out))
            return out

        return score

    def prewarm(self, s: LessonSession) -> None:
        """Score the teacher's clips for the lesson's items in the background, slowly,
        so answers later need only one Azure call each."""
        if self.pron is None:
            return

        def run() -> None:
            for item in s.lesson.new_items:
                if s.finished:
                    return
                if s.sounds and item.say:  # lesson 0's spelled-out words are typed, not scored
                    continue
                try:
                    clip = self.speaker.say(s._audio_text(item), role="teacher")
                    self.pron(clip, s._text(item.es))
                except Exception as e:
                    log.warning("prewarm %s: %s", item.id, e)
                time.sleep(PREWARM_GAP_S)

        threading.Thread(target=run, daemon=True).start()

    # --- serialising -----------------------------------------------------------------
    def audio_url(self, path: Path) -> str:
        key = hashlib.sha1(str(path).encode()).hexdigest()[:20]
        self.audio[key] = path
        return f"/api/audio/{key}"

    def step_json(self, s: LessonSession) -> dict[str, Any]:
        step: Step = s.current
        d = asdict(step)
        d["audio"] = [self.audio_url(p) for p in step.audio]
        d["slow_audio"] = self.audio_url(step.slow_audio) if step.slow_audio else None
        d["pieces"] = self.pieces_json(step.pieces)
        d["session_id"] = s.session_id
        return d

    def pieces_json(self, pieces: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**p, "audio": self.audio_url(p["audio"]), "slow": self.audio_url(p["slow"])} for p in pieces]

    def session(self, sid: int) -> LessonSession:
        """The open session, loading it from the database if the server restarted."""
        s = self.sessions.get(sid)
        if s is None:
            s = LessonSession.resume(
                sid, self.course, self.store, self.stt, self.speaker,
                pron=self.pron, language=self.profile.language,
                sound_tips=self.profile.pronunciation.get("tips"), partner=self.partner, texter=self.texter,
            )
            if s is None:
                raise HTTPException(404, "That lesson can't be resumed. Start it again from the lesson list.")
            if s.practice_round:
                s.pron = None  # practice rounds skip pronunciation scoring (Azure's free quota)
            self.sessions = {sid: s}
            if not s.finished:
                self.prewarm(s)
        return s

    @staticmethod
    def check_step(s: LessonSession, step_id: int) -> None:
        if s.current.id != step_id:
            raise HTTPException(409, "That step is already done.")


tutor: Tutor | None = None


def _save_upload(s: LessonSession, sid: int, stem: str, audio: UploadFile) -> Path:
    """Keep the learner's recording (for tuning checks later) as 16 kHz wav."""
    folder = RECORDINGS / f"{s.started:%Y%m%d-%H%M}-session-{sid}"
    folder.mkdir(parents=True, exist_ok=True)
    n = len(list(folder.glob(f"{stem}-*.wav"))) + 1
    raw = folder / f"{stem}-{n}.upload"
    raw.write_bytes(audio.file.read())
    wav = to_16k_wav(raw, raw.with_suffix(".wav"))
    raw.unlink()
    return wav


@asynccontextmanager
async def lifespan(app: FastAPI):
    global tutor
    tutor = Tutor()
    log.info("Loading speech-to-text model ...")
    tutor.load_stt()
    tutor.warm_up()
    log.info("Ready.")
    yield


app = FastAPI(title="Language Tutor", lifespan=lifespan)


class StartBody(BaseModel):
    lesson_id: int
    fresh: bool = False  # start over even if this lesson is partway through


class StepBody(BaseModel):
    step_id: int


class CanDoBody(BaseModel):
    step_id: int
    ratings: list[str]  # yes | mostly | not_yet, one per statement


@app.get("/api/lessons")
def lessons() -> list[dict[str, Any]]:
    with tutor.lock:  # one database connection, shared by the worker threads
        out = [
            {
                "id": l.id,
                "label": l.id,
                "unit": l.unit,
                "title": l.title,
                "goals": l.goals,
                "items": len(l.new_items),
                "status": tutor.store.lesson_status(l.id),
                "partway": tutor.store.open_session_id(l.id) is not None,
            }
            for l in sorted(tutor.course.lessons.values(), key=lambda l: l.id)
        ]
        if sounds_available(tutor.course):  # lesson 0, sounds and letters: any time, outside the units
            out.insert(0, {"id": SOUNDS_LESSON, "label": SOUNDS_SHOWN_AS, "unit": 0,
                           "title": tutor.course.sounds.get("title", ""), "goals": tutor.course.sounds.get("goals", []),
                           "items": 0, "status": tutor.store.lesson_status(SOUNDS_LESSON),
                           "partway": tutor.store.open_session_id(SOUNDS_LESSON) is not None, "extra": True})
        return out


class NameBody(BaseModel):
    name: str


@app.get("/api/settings")
def settings() -> dict[str, Any]:
    with tutor.lock:
        return {"name": tutor.store.get_setting("learner_name") or "",
                "gender": tutor.store.get_setting("learner_gender") or ""}


@app.post("/api/settings/name")
def set_name(body: NameBody) -> dict[str, Any]:
    """The learner's first name, for dialogues. Kept only in the local progress store."""
    name = " ".join(body.name.split())[:40]
    if not name:
        raise HTTPException(400, "Type a name.")
    with tutor.lock:
        tutor.store.set_setting("learner_name", name)
        return {"name": name}


class GenderBody(BaseModel):
    gender: str


@app.post("/api/settings/gender")
def set_gender(body: GenderBody) -> dict[str, Any]:
    """male, female or unspecified: so the tutor says encantado or encantada to you."""
    if body.gender not in ("male", "female", "unspecified"):
        raise HTTPException(400, "Pick male, female or unspecified.")
    with tutor.lock:
        tutor.store.set_setting("learner_gender", body.gender)
        return {"gender": body.gender}


@app.post("/api/sessions")
def start(body: StartBody) -> dict[str, Any]:
    if body.lesson_id not in tutor.course.lessons and not (
            body.lesson_id == SOUNDS_LESSON and sounds_available(tutor.course)):
        raise HTTPException(404, f"No lesson {body.lesson_id}")
    with tutor.lock:
        sid = None if body.fresh else tutor.store.open_session_id(body.lesson_id)
        if sid is not None:  # partway through this lesson: pick it up instead of starting over
            try:
                s = tutor.session(sid)
                if not s.finished:
                    tutor.sessions = {s.session_id: s}
                    return {"step": tutor.step_json(s)}
            except HTTPException:
                pass  # saved state unreadable: start afresh
        s = LessonSession(
            tutor.course, body.lesson_id, tutor.store, tutor.stt, tutor.speaker,
            pron=tutor.pron, language=tutor.profile.language,
            sound_tips=tutor.profile.pronunciation.get("tips"), partner=tutor.partner, texter=tutor.texter,
        )
        tutor.sessions = {s.session_id: s}  # one learner, one open lesson
        tutor.prewarm(s)
        return {"step": tutor.step_json(s)}


@app.post("/api/practice")
def practice() -> dict[str, Any]:
    """A practice round (about 10 minutes): continue one left partway, or start one on
    the phrases up to the last lesson finished. Answers aren't scored for pronunciation;
    the hard words (syllable help) are."""
    with tutor.lock:
        sid = tutor.store.open_session_id(PRACTICE_LESSON)
        if sid is not None:
            try:
                s = tutor.session(sid)
                if not s.finished:
                    tutor.sessions = {s.session_id: s}
                    return {"step": tutor.step_json(s)}
            except HTTPException:
                pass
        done = [l.id for l in tutor.course.lessons.values() if tutor.store.lesson_status(l.id) == "done"]
        if not done:
            raise HTTPException(404, "Finish a lesson first: practice reviews what you've learned.")
        words = hard_words(tutor.store, tutor.profile.language) if tutor.pron else []
        spec = practice_spec(tutor.course, max(done), random.Random(), words=words)
        s = LessonSession(
            tutor.course, spec["base"], tutor.store, tutor.stt, tutor.speaker,
            pron=tutor.pron, language=tutor.profile.language,
            sound_tips=tutor.profile.pronunciation.get("tips"), partner=tutor.partner, texter=tutor.texter, practice=spec,
        )
        s.pron = None  # answers aren't scored (Azure's free quota); s.word_pron still is
        tutor.sessions = {s.session_id: s}
        tutor.prewarm(s)
        return {"step": tutor.step_json(s)}


@app.get("/api/units")
def units() -> list[dict[str, Any]]:
    """Unit numbers and titles, for grouping the lesson list."""
    return [{"id": int(u["id"]), "title": u.get("title", "")} for u in tutor.course.raw.get("units") or []]


@app.get("/api/patterns")
def patterns() -> list[dict[str, Any]]:
    """The "who?" tables shown in lessons so far, to look back at from the home page."""
    with tutor.lock:
        seen = set(json.loads(tutor.store.get_setting(PATTERNS_SEEN) or "[]"))
        out = []
        for p in tutor.course.patterns.values():
            if p.id not in seen:
                continue
            rows = form_table(tutor.course, p)
            for r in rows:
                said = f"{r['who_es'].split(' / ')[0]} {r['form']}".strip()
                r["audio"] = tutor.audio_url(tutor.speaker.say(said, role="teacher"))
            out.append({"id": p.id, "title": p.title, "notes": p.notes, "rows": rows})
        return out


@app.get("/api/sessions/open")
def open_session() -> dict[str, Any]:
    """The unfinished lesson to pick up, if any (survives server restarts)."""
    with tutor.lock:
        sid = tutor.store.open_session_id()
        if sid is None:
            return {"step": None}
        try:
            s = tutor.session(sid)
        except HTTPException:
            return {"step": None}
        if s.finished:
            return {"step": None}
        d = tutor.step_json(s)
        d["lesson_title"] = s.lesson.title
        d["lesson_id"] = SOUNDS_SHOWN_AS if s.sounds else s.lesson.id
        d["practice"] = bool(s.practice_round)
        return {"step": d}


@app.get("/api/sessions/{sid}")
def current(sid: int) -> dict[str, Any]:
    with tutor.lock:
        return {"step": tutor.step_json(tutor.session(sid))}


@app.post("/api/sessions/{sid}/next")
def next_step(sid: int, body: StepBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        s.advance()
        return {"step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/skip")
def skip(sid: int, body: StepBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        s.skip()
        return {"step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/cando")
def cando(sid: int, body: CanDoBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            s.cando(body.ratings)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/answer")
def answer(
    sid: int,
    step_id: int = Form(...),
    latency_ms: int | None = Form(None),
    audio: UploadFile = File(...),
) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, step_id)
        wav = _save_upload(s, sid, f"step-{step_id:03d}", audio)
        fb, _ = s.answer(wav, latency_ms=latency_ms)
        return {"feedback": fb.to_dict(), "step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/hear-answer")
def hear_answer(sid: int, body: StepBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            s.hear_answer()
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}


class ChooseBody(BaseModel):
    step_id: int
    choice: int
    latency_ms: int | None = None


@app.post("/api/sessions/{sid}/choose")
def choose(sid: int, body: ChooseBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            fb, _ = s.choose(body.choice, latency_ms=body.latency_ms)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"feedback": fb.to_dict(), "step": tutor.step_json(s), "can_undo": s.can_undo}


@app.post("/api/sessions/{sid}/undo")
def undo(sid: int, body: StepBody) -> dict[str, Any]:
    """Take back the last wrong pick ("wrong button"); body.step_id is the step shown after it."""
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            s.undo()
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"step": tutor.step_json(s)}


class TypeBody(BaseModel):
    step_id: int
    text: str
    latency_ms: int | None = None


@app.post("/api/sessions/{sid}/type")
def type_answer(sid: int, body: TypeBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            fb, _ = s.type_answer(body.text[:200], latency_ms=body.latency_ms)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"feedback": fb.to_dict(), "step": tutor.step_json(s)}


class AskBody(BaseModel):
    question: str = ""
    why: bool = False  # the one-tap "Why?" after a miss (question not needed)
    feedback: dict[str, Any] | None = None  # the last answer: heard, expected, verdict, note, weak sounds
    card: dict[str, Any] | None = None  # the card on screen: kind, item_id, es, en


@app.post("/api/sessions/{sid}/ask")
def ask(sid: int, body: AskBody) -> dict[str, Any]:
    """A question for the LLM tutor during a lesson. Doesn't change the lesson."""
    if not body.question.strip() and not body.why:
        raise HTTPException(400, "Type a question.")
    with tutor.lock:
        s = tutor.session(sid)
        ctx = s.tutor_context(body.card)
        if body.feedback:
            fb = {k: s._hide_name(str(v))[:200] for k, v in body.feedback.items()
                  if k in ("heard", "expected", "verdict", "note")}
            weak = body.feedback.get("weak")
            if isinstance(weak, list):
                fb["weak"] = [s._hide_name(str(w))[:80] for w in weak[:6]]
            ctx["feedback"] = fb
        try:
            a = tutor_ask(
                tutor.llm, question=s._hide_name(body.question), context=ctx,
                language=tutor.profile.name, instruction=tutor.instruction,
                dialect=tutor.profile.tutor.get("dialect", ""), session_id=sid, why=body.why,
            )
        except TutorUnavailable as e:
            raise HTTPException(503, str(e)) from e
        examples = []
        for ex in a.examples[:3]:
            es = s._fill(ex.es)
            try:
                url = tutor.audio_url(tutor.speaker.say(s._fill(ex.es, audio=True), role="teacher"))
            except Exception as e:  # a missing clip shouldn't lose the answer
                log.warning("no audio for example %r: %s", es, e)
                url = ""
            examples.append({"es": es, "en": s._fill(ex.en, english=True), "audio": url})
        return {"answer": s._fill(a.answer, english=True), "examples": examples}


@app.post("/api/ask")
def ask_between_lessons(body: AskBody) -> dict[str, Any]:
    """A question for the tutor outside a lesson (home screen): it knows every phrase from
    the lessons finished so far."""
    if not body.question.strip():
        raise HTTPException(400, "Type a question.")
    with tutor.lock:
        done = [lid for lid in sorted(tutor.course.lessons) if tutor.store.lesson_status(lid) == "done"]
        last = done[-1] if done else 0
        title = tutor.course.lessons[last].title if last else "none yet"
        ctx = {"lesson_id": last, "lesson_title": f"between lessons (on the home screen); last finished: {title}",
               "known": [f"{it.es} = {it.en}" for it in tutor.course.items_up_to(last)]}
        name = tutor.store.get_setting("learner_name") or ""
        try:
            a = tutor_ask(tutor.llm, question=body.question, context=ctx, language=tutor.profile.name,
                          instruction=tutor.instruction, dialect=tutor.profile.tutor.get("dialect", ""))
        except TutorUnavailable as e:
            raise HTTPException(503, str(e)) from e
        examples = []
        for ex in a.examples[:3]:
            es = personalise(ex.es, name)
            try:
                url = tutor.audio_url(tutor.speaker.say(es, role="teacher"))
            except Exception as e:  # a missing clip shouldn't lose the answer
                log.warning("no audio for example %r: %s", es, e)
                url = ""
            examples.append({"es": es, "en": personalise(ex.en, name), "audio": url})
        return {"answer": personalise(a.answer, name), "examples": examples}


@app.post("/api/sessions/{sid}/chat")
def chat(sid: int, step_id: int = Form(...), audio: UploadFile = File(...)) -> dict[str, Any]:
    """The learner's line in the end-of-lesson conversation; returns the character's reply."""
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, step_id)
        wav = _save_upload(s, sid, f"chat-{step_id:03d}", audio)
        try:
            fb, _ = s.chat_answer(wav)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"feedback": fb.to_dict(), "step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/chat/redo")
def chat_redo(sid: int, body: StepBody) -> dict[str, Any]:
    """Take back the last line (it was heard wrong) and say it again."""
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            s.chat_redo()
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"step": tutor.step_json(s)}


@app.post("/api/sessions/{sid}/chat/slow")
def chat_slow(sid: int, body: StepBody) -> dict[str, Any]:
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            return {"audio": tutor.audio_url(s.chat_slow_audio())}
        except ValueError as e:
            raise HTTPException(400, str(e)) from e


@app.post("/api/sessions/{sid}/practice")
def practice(sid: int, item_id: str = Form(...), audio: UploadFile = File(...)) -> dict[str, Any]:
    """An extra try at an item already answered; checked and scored, not recorded."""
    with tutor.lock:
        s = tutor.session(sid)
        kind, _, key = item_id.rpartition(":")  # "chamo-chama", or "speech:1", "turn:3", "fix:0"
        try:
            s._target(kind, key)
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise HTTPException(404, f"No item {item_id!r}") from e
        wav = _save_upload(s, sid, f"practice-{item_id}", audio)
        return {"feedback": s.practice(item_id, wav).to_dict()}


class TextBody(BaseModel):
    step_id: int
    text: str


@app.post("/api/sessions/{sid}/text")
def text_message(sid: int, body: TextBody) -> dict[str, Any]:
    """The learner's message in the texting exercise; returns the chat with the reply."""
    with tutor.lock:
        s = tutor.session(sid)
        tutor.check_step(s, body.step_id)
        try:
            s.text_answer(body.text)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except TutorUnavailable as e:
            raise HTTPException(503, str(e)) from e
        return {"step": tutor.step_json(s)}


class WordBody(BaseModel):
    word: str
    weak: int  # the weak syllable, counted from 0


@app.post("/api/sessions/{sid}/word")
def word_pieces(sid: int, body: WordBody) -> dict[str, Any]:
    """Syllable help for a word: the pieces to build it up from its weak syllable."""
    word = body.word.strip().lower()
    if not word or len(word) > 40 or not all(c.isalpha() for c in word):
        raise HTTPException(400, "Not a word.")
    with tutor.lock:
        s = tutor.session(sid)
        if s.word_pron is None:
            raise HTTPException(503, "Pronunciation scoring is off.")
        pieces = s.word_pieces(word, body.weak)
        if not pieces:
            raise HTTPException(400, "That word has only one syllable.")
        return {"word": word, "pieces": tutor.pieces_json(pieces)}


@app.post("/api/sessions/{sid}/word/score")
def word_score(sid: int, piece: str = Form(...), word: str = Form(""), audio: UploadFile = File(...)) -> dict[str, Any]:
    """Score one try at a build-up piece. Changes nothing in the schedule."""
    with tutor.lock:
        s = tutor.session(sid)
        wav = _save_upload(s, sid, f"word-{''.join(c for c in piece.lower() if c.isalpha())[:20]}", audio)
        try:
            pron = s.score_piece(wav, piece, word)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"pron": asdict(pron) if pron else None}


@app.get("/api/sessions/{sid}/note")
def lesson_note(sid: int) -> dict[str, Any]:
    """The tutor's note on a finished lesson (written the first time it's asked for), and
    the unit report after a review lesson."""
    with tutor.lock:
        row = tutor.store.get_note(sid)
        if row is None:
            srow = tutor.store.db.execute("SELECT ended FROM sessions WHERE id = ?", (sid,)).fetchone()
            if srow is None or not srow["ended"]:
                raise HTTPException(409, "The lesson isn't finished yet.")
            stats = lesson_stats(tutor.store, tutor.course, sid)
            if stats["review_lesson"]:  # once a week or so: shrink the recordings
                threading.Thread(target=recordings.compress, args=(RECORDINGS,), daemon=True).start()
            try:
                note = tutor.notes.note(stats, review_candidates(stats), form_candidates(stats))
            except TutorUnavailable as e:
                raise HTTPException(503, str(e)) from e
            report = None
            if stats["review_lesson"]:
                try:
                    report = tutor.notes.report(unit_stats(tutor.store, tutor.course, sid))
                except TutorUnavailable as e:
                    log.warning("no review report: %s", e)
            tutor.store.save_note(sid, stats["lesson_id"], json.dumps(stats, ensure_ascii=False),
                                  note.model_dump_json(), report.model_dump_json() if report else None)
            if report:
                _write_report(stats, report)
            row = tutor.store.get_note(sid)
        name = tutor.store.get_setting("learner_name") or "you"
        note = json.loads(row["note"])
        out: dict[str, Any] = {"note": personalise(note["note"], name),
                               "for_tomorrow": personalise(note["for_tomorrow"], name)}
        if row["report"]:
            out["report"] = json.loads(row["report"])
        return out


def _write_report(stats: dict[str, Any], report: Any) -> None:
    """A review report as Markdown in data/reports, for reading at the review."""
    REPORTS.mkdir(parents=True, exist_ok=True)
    lines = [f"# Review after lesson {stats['lesson_id']} ({stats['date']})", "", report.summary, "",
             "## Sticking", *[f"- {x}" for x in report.sticking], "",
             "## Not sticking yet", *[f"- {x}" for x in report.struggling], "",
             "## Suggestions", *[f"- **{x.change}** {x.why}" for x in report.suggestions], ""]
    (REPORTS / f"lesson-{stats['lesson_id']:02d}-session-{stats['session_id']}.md").write_text("\n".join(lines))


@app.get("/api/audio/{key}")
def audio(key: str) -> FileResponse:
    path = tutor.audio.get(key)
    if path is None or not path.exists():
        raise HTTPException(404, "Unknown audio")
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "max-age=86400"})


# Built frontend (npm run build in web/). During development, Vite serves it instead.
if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
