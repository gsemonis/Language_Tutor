# Lesson engine and LLM tools: design

Status: **draft v1 (2026-12-01)**, for review. Independent of backend language
and hosting. Builds on decisions in `OPEN_QUESTIONS.md` (engine + LLM with tools,
Haiku 5.5) and the research in `docs/teaching_research.md`.

## 1. Responsibilities

| Lesson engine (code) | LLM teacher (Haiku 5.5, via tools) |
|---|---|
| Loads course and lesson files | Feedback on near-misses (prompt, then model) |
| Owns learner data: cards, review schedule, logs | Answers the learner's questions |
| Runs fixed-answer phases: listen, say it, connected speech, recall drills | Runs role-play tasks (unit 4+) and free conversation |
| Checks answers against expected text | Decides pacing in open phases ("one more round on buenos/buenas") |
| Picks review items (FSRS) and records results | Writes the wrap-up summary |
| Plays saved audio; requests live TTS only for new text | Never stores state itself: everything goes through tools |

Rule of thumb: **if an answer is fixed, the engine judges it; if judgement is needed, the LLM does, using engine tools.**

## 2. Data model

### Course content (read-only, from YAML)
- **Course**: units, session template, tutor policy.
- **Lesson**: id, unit, goals, notes, `new_items`, `connected_speech`, `dialogue` or `task`.
- **Item**: `id`, `es`, `en`, `notes`, `tier` (core/culture), optional `accept` (other correct answers, e.g. `["adiós"]` for chao).
  - **Change needed:** items need **stable ids** so progress survives edits. Proposal: `id: hola`, unique within the course; `tools/check_course.py` validates them.

### Learner progress (database)
```
Learner        id, name, settings (instruction language, slow speed, voice prefs)
Card           id, learner_id, item_id, facet, fsrs_state{stability, difficulty,
               due, last_review, reps, lapses, state}
ReviewLog      id, card_id, at, rating, phase, prompt_shown, expected, transcript,
               typed_answer, check_result, pron_scores?, latency_ms, hints_used
Session        id, learner_id, lesson_id, started, ended, phase_times, summary
LessonProgress learner_id, lesson_id, status (new/started/done), completed_at
AudioAsset     key (engine, voice, speed, text hash) → file or blob URL
```

**Facets.** Each item becomes two cards with separate schedules, because recognising and producing are different skills:
- `recognize`: hear Spanish → give the meaning
- `produce`: see or hear English → say the Spanish

Pronunciation is scored during `produce` reviews; it isn't a separate card.

## 3. Spaced repetition: FSRS

- **FSRS** (Free Spaced Repetition Scheduler; Anki's default since 23.12). It models each card's *difficulty*, *stability* and *retrievability*, and schedules the next review for when recall probability drops to the target.
- **Target retention 0.9** to start.
- Default parameters at first; once a few hundred reviews have built up, fit personal parameters with the FSRS optimiser.
- Implementations are maintained in Python, TypeScript and Rust by the open-spaced-repetition project. A .NET port needs checking; if none is good, the scheduler is small enough to port.
- **Ratings are inferred, not self-reported.** The learner never presses Again/Good:

| What happened | Rating |
|---|---|
| Wrong, or needed the answer | **Again** |
| Correct after a prompt, or slow (latency > threshold) | **Hard** |
| Correct first try | **Good** |
| Correct, fast, and pronunciation score high | **Easy** |

- **Review load.** With about 10 new items a day and 2 facets, steady-state load could reach 60–100 due cards a day, more than the 6-minute review slot holds. So:
  - review cards are also used inside the drill phase (drills mix due cards with today's items)
  - the session takes due cards in order of **lowest retrievability first** and stops at the time budget; FSRS handles overdue cards correctly
  - if the backlog keeps growing, the engine reduces new items per lesson; the LLM flags this at unit review

## 4. Session flow

A session is a state machine over the course `session_template` phases:

```
start → review → listen_first → say_it → connected_speech → drills → dialogue_or_task → wrap_up → end
```

Each phase produces **steps**. A step is one exchange: the engine sends a *prompt event* to the UI, the UI returns a *response*, and the engine checks it and sends *feedback*.

| Phase | Driven by | Steps |
|---|---|---|
| review | engine | due cards: produce (EN → say ES) or recognize (ES audio → say/type meaning) |
| listen_first | engine | each new item ×3 in rotating voices, text + meaning shown, no response |
| say_it | engine | play model → learner repeats → check + pronunciation score |
| connected_speech | engine | play natural-speed phrase → count / repeat / spot |
| drills | engine | recall mix of today's items and due cards, both facets |
| dialogue_or_task | engine (units 1–3, scripted) / **LLM** (unit 4+, task) | learner plays a role |
| wrap_up | **LLM** | summary from the session log; what's coming back tomorrow |

**Hand-offs from engine to LLM** happen at any point when:
1. the answer check returns **near_miss** or **wrong** after the first attempt: the LLM gives the self-correction prompt and, if needed, the correct model;
2. the learner **asks something** (a "?" button, or a transcript that doesn't match and looks like a question or English);
3. the phase is an LLM-run phase.

The LLM returns control with `resume()`.

## 5. Answer checking

Pipeline from expected text plus learner response (transcript or typed):

1. **Normalise:** lowercase; strip punctuation, ¡¿ and accents (accents are checked separately for typed answers only).
2. **Exact or accepted:** match against `es` and `accept[]` → **correct**.
3. **Phonetic match** for spoken answers. Spanish normalisations that sound alike: b/v; ll/y; c(e,i)/z/s; silent h; Venezuelan s-aspiration (final or pre-consonant s optional); -ado/-ao. A match here → **correct**.
4. **Near-miss:** token edit distance ≤ 1, or character similarity ≥ 0.8 → **near_miss**, with the differing tokens marked.
5. No speech or low no-speech confidence → **unclear** (ask again; not counted).
6. Otherwise → **wrong**.
7. **Pronunciation** (when Azure is available): accuracy, fluency and completeness against the expected text. It affects the rating (Easy) and feedback, never correct/wrong alone.

Speech-to-text is called with the expected language. Wrong-language detection, e.g. the learner answering in English, is passed to the LLM as context.

## 6. LLM tools

The LLM sees the tutor policy, the learner profile, the current lesson, a compact list of **known vocabulary**, and recent errors. These are cached between turns (prompt caching), so only new turns cost much.

| Tool | Purpose |
|---|---|
| `get_session_state()` | phase, step, time left, today's items, recent results |
| `known_vocabulary(limit?)` | items the learner knows (by stability), to keep its Spanish comprehensible |
| `lookup_item(text)` | is this a course item? meaning, notes, learner's history with it |
| `speak(text, role="teacher"\|"partner"\|"english", slow=false)` | say a line; live TTS, cached |
| `play_item(item_id, voice_variant?, slow?)` | play saved item audio |
| `listen(expected?, language="es")` | open the mic; returns transcript + check result if `expected` given |
| `check_answer(expected, response)` | run the checking pipeline on any text |
| `record_result(item_id, facet, outcome, hints_used)` | log a result; the engine turns it into an FSRS rating |
| `next_review_item(facet?)` | next due card, lowest retrievability first |
| `show(text, kind="caption"\|"hint"\|"note")` | display text without speaking |
| `resume()` | hand control back to the engine |

**Guardrails in the system prompt:**
- Spanish limited to known vocabulary plus the current lesson, at most one unfamiliar word per turn, glossed.
- Follow `tutor_policy` (prompt, then model; one correction at a time).
- Keep turns short (≤ 2 sentences spoken).
- Never invent course progress; use the tools.

## 7. Cost and latency (estimates, to measure)

- **Engine phases:** no LLM; responses ≈ STT time (0.3–1 s local, similar with Azure streaming).
- **LLM turns:** about 1–2 s for Haiku plus TTS. Expect 10–30 LLM turns per session, mostly in tasks and conversation.
- **Cost:** roughly 1–3¢ per session with Haiku and prompt caching, about $1/month.

## 8. UI events (for the frontend; transport TBD: SignalR or WebSocket)

Server → client:
- `phase(name, time_budget)`
- `play(audio_url, caption?, translation?)`
- `show(text, kind)`
- `listen(expected_lang, mode="focus"|"tap", timeout)`
- `feedback(result, expected, heard, diff, pron?)`
- `summary(...)`

Client → server:
- `response(transcript | typed_text, audio_ref?, latency_ms)`
- `ask(question)`
- `control(replay | slower | skip | pause)`

## 9. Open points
1. **Item ids:** add explicit `id` to every item (proposed), or derive them?
2. **Rating thresholds:** what counts as "slow" (start at about 5 s from prompt to first speech) and as a "high" pronunciation score (start at 85)?
3. **Facets:** are two per item enough? Add a typed `spell` facet later?
4. **Unit-1 review phase:** with no earlier items, the review time goes to extra listen_first and say_it rounds.
5. **Pronunciation and accent in typed answers:** count missing accents (*esta* vs *está*) as near-miss or correct?
