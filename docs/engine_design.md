# Lesson engine and LLM tools: design

Status: **draft v1 (2026-12-01)**, for review. Independent of backend language
and hosting. Builds on `docs/architecture.md` (engine + LLM with tools)
and the research in `docs/teaching_research.md`.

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

**Revised 2026-12-21: single calls, not a tool-using agent.** The engine keeps control of the lesson; it calls the LLM only where judgement is needed, one request at a time, each with a fixed reply shape (structured output, `langtutor/tutor/`). This keeps steps fast and testable; the tool list in section 6 stays as a menu of context the engine can pass in, not tools the LLM calls. Every call is logged with its cost in `tutor_log`, and a monthly budget (default $5, `LANGTUTOR_LLM_BUDGET`) stops calls before it is passed. The learner's name is sent as `{name}` and filled in locally. Built so far: **Ask** (a question from any lesson screen; about 2 s and $0.0002 per question), the **end-of-lesson conversation** (from lesson 3, after the dialogue; `langtutor/tutor/chat.py`), and **"Why?"** after a miss (one tap, or W: the Ask panel opens with the question sent; the tutor sees the card, the answer given, the expected one and the weakest sounds, says when speech recognition probably misheard, and is logged as `why`; only once the answer is final, so it never gives away a retry). Ask and Why are sent the card on screen, since after an answer the session has already moved to the next step.

**Progress notes (built 2026-12-21; how much they may change is to be re-reviewed after lesson 7).** When a lesson ends, code counts the numbers (`langtutor/engine/progress.py`: minutes, right-first-try by card type with percentages, misses and how, items missed in 2+ lessons, pronunciation against the teacher, weak sounds, answer times, Ask/Why use, the conversation, the last 5 lessons for trends; the learner's name hidden). Haiku writes a 3-4 sentence note from them (`langtutor/tutor/notes.py`), shown on the summary screen with one thing for next time, and stored in `lesson_notes`. The note may change only two things in the next lesson, checked by code: up to 6 items (from those missed today or in several lessons) come first in the mixed review, and one sound from the profile's tip list gets a short drill (2-3 known phrases with it, repeated like "say it", right after the intro). The next lesson's start screen shows "From your last lesson: ...". Each note is applied once: by the first lesson using it that is finished (a lesson started over keeps it). After a review lesson (6, 12, ...) a fuller unit report (summary, what's sticking, what isn't, 1-4 suggestions on pace, items per lesson, length) is shown and saved as Markdown in `data/reports/` to read and decide on at the review. About $0.0004 per note and $0.0013 per report.

**The end-of-lesson conversation.** A character from the lesson's dialogue (same voice) talks with the learner for a few turns (see "Length" below) toward a small goal the tutor writes from the lesson goals. A lesson can name the character and give the scene's steps in a `conversation:` block (name, gender, speaker, role, steps); write one for every new lesson. Without it, lesson 6's scene mixed up the friend and her mother, and Haiku follows a list of steps far better than a list of don'ts. In every scene the tutor and the learner are the only two people talking, nothing is asked twice, and a goodbye from the fewest turns on ends it. Lines use only phrases the learner has met, plus at most one new word, glossed. No corrections during it (course policy and research: let slips pass, prompt rather than recast): slips are noted, and when the character can't understand it asks "¿Cómo?" so the learner repairs it. Afterwards: one specific "well done" and up to 3 takeaways (only real problems), each heard and said back, checked and scored but not rated. Spanish is hidden until "Show text"; Help gives an English idea, then the Spanish; Slower replays slowly; "That's not what I said" takes back a misheard line. One Whisper pass, no hint (hints invent words on free speech). Haiku keeps thinking on at low effort: without it replies came in ~1.4 s instead of ~2.9 s but lost the thread and strayed outside the known phrases. Measured on lesson 3 with real speech: 3-7 s per turn including speech recognition, about $0.005 per conversation. If the tutor is down at the start, the conversation is skipped; mid-way, the learner can retry or skip; if the wrap-up fails, the slips noted during the conversation become the takeaways.

## 2. Data model

### Course content (read-only, from YAML)
- **Course**: units, session template, tutor policy.
- **Lesson**: id, unit, goals, notes, `new_items`, `connected_speech`, `dialogue` or `task`.
- **Item**: `id`, `es`, `en`, `notes`, `tier` (core/culture), optional `accept` (other correct answers, e.g. `["adiós"]` for chao).
  - Items have **explicit stable ids** (decided 2026-12-16) so progress survives edits to the text or order: e.g. `id: hola`, `id: buenos-dias`, unique within the course. An item that reappears in a later lesson reuses its id. `tools/check_course.py` validates them (missing, duplicate, malformed).

### Learner progress (database)
```
Settings       key → value: learner_name (asked once on first run; fills {name} in dialogues), later instruction language, slow speed, voice prefs
Card           id, learner_id, item_id, facet, fsrs_state{stability, difficulty,
               due, last_review, reps, lapses, state}
ReviewLog      id, card_id, at, rating, phase, prompt_shown, expected, transcript,
               typed_answer, check_result, pron_scores?, latency_ms, hints_used
Session        id, learner_id, lesson_id, started, ended, phase_times, summary
LessonProgress learner_id, lesson_id, status (new/started/done), completed_at
AudioAsset     key (engine, voice, speed, text hash) → file or blob URL
```

**Facets.** Each item becomes up to four cards with separate schedules, because these are different skills (written and spoken word forms are only partly linked in L2 learners; see `docs/teaching_research.md`):
- `recognize`: hear Spanish → give the meaning
- `produce`: see or hear English → say the Spanish
- `write`: see English → type the Spanish, the way you'd text it (the learner texts in Spanish every day). Unlocked after the item's first successful `produce` review, so speaking comes first.
- `read`: see Spanish text (no audio) → give the meaning. Unlocked after the item's first successful `write` review. Spanish spelling is regular, so this should stabilise quickly and cost little review time.

Spanish text is shown while audio plays in listen_first and say_it (hearing and reading together helps link the two forms).

Reading and writing are also practised in context with a **texting exercise** (see section 4).

In a session, due `write` cards are "type it" steps and due `read` cards are "read it" steps, mixed into the review with the others (interleaving). Cards never reviewed all look most at risk, so at most 8 new `write` and 4 new `read` cards are taken per session; the rest wait (built 2026-12-21).

**Wrong button.** After a wrong pick on a "what does it mean?" or "read it" step, the learner can take it back ("Oops, wrong button", or U): the card's schedule, the log entry and the queue go back to how they were and the step is shown again. No confirm step, since it would slow every right answer. Undos are counted in the lesson summary, so the review report shows if they are frequent (decided 2026-12-21).

Pronunciation is scored during `produce` reviews; it isn't a separate card.

## 3. Spaced repetition: FSRS

- **FSRS** (Free Spaced Repetition Scheduler; Anki's default since 23.12). It models each card's *difficulty*, *stability* and *retrievability*, and schedules the next review for when recall probability drops to the target.
- **Target retention 0.9** to start.
- Default parameters at first; once a few hundred reviews have built up, fit personal parameters with the FSRS optimiser.
- Use the maintained Python implementation from the open-spaced-repetition project (`fsrs` package); the backend is Python.
- **Ratings are inferred, not self-reported.** The learner never presses Again/Good (decided 2026-12-16):

| What happened | Rating |
|---|---|
| Wrong, or needed the answer | **Again**, and the card comes back later **in the same session** until recalled correctly once (successive relearning) |
| Correct, but only after a hint or a second try | **Hard** |
| Correct first try | **Good** (the normal case) |
| Correct first try, **faster than the learner's own usual time** for that facet, and (for spoken answers) pronunciation close to the native reference | **Easy** |

- **Why this shape:** FSRS works about as well with mostly Again/Good, and Hard is the most misused rating when it depends on judgement. So Hard is objective here (hint or retry), not "felt slow". Response time is a real measure of automaticity, but evidence that scheduling by speed beats plain spaced repetition is thin, so speed only decides Easy.
- **Speed:** for the first 2 weeks it's **logged only** (no Easy from speed). After that, "fast" means faster than the learner's median latency for that facet (from the end of the prompt to the start of the answer), so long phrases aren't penalised and the bar moves as the learner improves.
- **Pronunciation "close to native":** the teacher's audio for each item is scored once with the same assessment, and the learner's overall score must be within about 5 points of it, with no single sound far below the same sound in the reference. This handles items that score low even for native voices (e.g. "Hola" ≈ 70) and Venezuelan forms (the reference is the respelled audio). Thresholds are tuned from logs.

- **Review load.** With about 10 new items a day and 3 facets (`write` unlocked later), steady-state load could reach 60–100 due cards a day, more than the 6-minute review slot holds. So:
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
| review | engine | due cards: produce (EN → say ES), recognize (ES audio → say/type meaning) or write (EN → type ES) |
| listen_first | engine | each new item ×3 in rotating voices, text + meaning shown, no response. In lesson 1, which has nothing to review, the review time goes to extra listen_first and say_it rounds |
| say_it | engine | play model → learner repeats → check + pronunciation score |
| connected_speech | engine | play natural-speed phrase → count / repeat / spot |
| drills | engine | recall mix of today's items and due cards, all unlocked facets. Ends with a **texting exercise**: read a short WhatsApp-style message built from known items, written the way people really text, and type a reply. Units 1–3: scripted from the lesson's dialogue; later: written by the LLM |
| dialogue_or_task | engine (units 1–3, scripted) / **LLM** (unit 4+, task) | learner plays a role |
| wrap_up | **LLM** | summary from the session log; what's coming back tomorrow |

**Hand-offs from engine to LLM** happen at any point when:
1. the answer check returns **near_miss** or **wrong** after the first attempt: the LLM gives the self-correction prompt and, if needed, the correct model;
2. the learner **asks something** (a "?" button, or a transcript that doesn't match and looks like a question or English);
3. the phase is an LLM-run phase.

The LLM returns control with `resume()`.

**Lesson 0: Sounds and letters (built 2026-12-28).** Outside the numbered lessons, listed on the home page under "Any time", open whenever the learner likes (engine/sounds.py, content in the course's sounds.yaml). Part 1: 17 sounds (the five vowels, then the letters that don't sound like English: r, rr, d, b/v, h, j, g/gue/gui, c/z/qu, s, ll/y, ñ, ch). Each gets a screen with the tip, the sound on its own (it plays first) and two words the learner knows, then a say step per word, scored and with syllable help as usual: single sounds are too short to score reliably, so the words are. Part 2: the letter names (Venezuelan: "be larga", "ve corta", "doble ve", "ye", "zeta"), said back four at a time; four words heard spelled out and typed (a retry doesn't show the word); three words spelled out loud. Its words aren't course items: no review cards, not in the known phrases, and it never takes the last lesson's note. Stored as lesson_id -1 (practice rounds already use 0), shown as 0. Speech recognition writes letter names as capitals ("E. F. G. H.", "B. Larga", "C. U."), accepted as written; other mishearings go to the pronunciation score, which here also decides near misses ("J. O." for "ye, o").

**Practice more (built 2026-12-26).** An extra round of about 10 minutes, on demand from the home page, best later in the day. It reviews up to 15 cards: items missed earlier today (up to 5), then due cards (waiting typing and reading cards too, at most 4), with room kept for 3 listening cards of the weakest items, then the weakest. Then 3 make-your-own prompts from lessons up to the last one finished, and a 6-turn conversation in the scene of one of the last three lessons. No new items, and answers aren't scored for pronunciation (Azure's free quota); the hard words are (see Syllable help). The cards are real reviews and update the schedule. A round is a session with lesson_id 0: it doesn't change lesson progress or take the last lesson's note, it can be continued if left partway, and the next lesson's progress note sees how many rounds there were and how they went. About $0.005 a round.

**Make your own (swap a word, from unit 2, built 2026-12-26).** After the mixed review and before the natural-speed lines, about 5 English prompts ask the learner to say a known frame with one slot changed ("Say she's from Venezuela." → *Ella es de Venezuela.*), some about the learner ("soy de ..." accepts any place). The lesson's `swap_a_word` list gives each prompt's answer, other accepted forms and the frame, shown as a hint. Checked by code only, with one retry on a near miss; not rated or scheduled; counted in the summary and the progress note. An accepted answer that differs from the shown one isn't scored for pronunciation against it. Spoken answers with numbers written as digits ("6", "0414-15") count as the number words.

**Syllable help (built 2026-12-26).** Azure scores each Spanish sound but gives syllable scores only for English, so the language profile's rules group the sounds into syllables (langtutor/speech/sounds.py: ché·ve·re, sien·to, tam·bién). After a scored answer, a word with a weak sound shows by syllable, and a word of two or more syllables gets a "Practise this word" button: the word is built up from its weak syllable to the end (re, ve·re, ché·ve·re; ché, ché·ve·re when the first is weak; at most 4 pieces), the teacher's clip first each time (a Slower button too), each try scored against the teacher's own score for the same piece. A check on 2026-12-26 found that Azure scores pieces of two or more syllables reliably and lone syllables only sometimes (teacher "re" 93, "ve" 71), so a one-syllable piece is scored only if the teacher's clip of it scores 85 or more; otherwise it's listen and repeat. Nothing here is rated or logged; the recordings are kept. Practice rounds add "Hard words": up to 3 words of two or more syllables with a weak syllable in at least 2 of their latest 6 scored tries, built up the same way with the tip for the sound that was weak most often (about 10 short scoring calls a round). Evidence for build-up practice is modest; it's common classroom practice for hard words.

**Texting (from lesson 8, built 2026-12-27).** After the spoken conversation and its takeaways, the lesson's character texts the learner, WhatsApp style (langtutor/tutor/texting.py, Claude Haiku, about $0.004 a chat). The learner types; the length grows with the unit (see "Length" below), and once the goal is done the character closes rather than asking more. The character uses only known phrases and texts like people do: accents and ¿ ¡ often left out, and short forms from the language profile's list (`texting.short_forms`: jaja, q, bn, tb, ...), each allowed only once its full words are known and introduced two per chat; the first time, a short form shows its full form, and tapping any message shows it in full with its meaning. The learner writes normally: short forms, missing accents and short answers aren't mistakes. A real mistake (wrong word or form, a reply that ignores the question; tú to a character who says usted) gets a "Better:" line under the learner's message with the full version and why, and the chat carries on (a recast). Help gives an idea in English, then the Spanish. From lesson 10 (`voice_notes_from_lesson`), the character's second message is a voice note, its text shown once replied to. Not rated or scheduled; the progress note sees the replies, how many needed a correction and which short forms were new. The short forms introduced are kept in the settings table (`texting_forms_seen`). Not in practice rounds for now.

**Length of the conversation and texting (2026-12-28).** (fewest, most) learner turns grow with the unit: units 1-2, 3-6 spoken turns and 2-4 texts; then one more of each per unit, up to 10 spoken and 8 texts (`turn_limits` in session.py). In lessons 8-9 the old 4-8 and 4-6 were more than the known phrases could fill: the texting character repeated itself and asked what was already answered, and the learner found both too long for what they know. Review lessons keep 4-8 spoken turns; practice rounds at most 6. The texting prompt also keeps one register (no slang such as pana with usted), uses new short forms only where they fit, and doesn't open by answering a question nobody asked.

**Review lessons (lesson 6 of each unit, built 2026-12-25).** No new items. In order: the note's sound drill; a **recall round** of the unit's 30 weakest items, worst first (lowest FSRS chance of recall, less 0.15 for each past lesson the item was missed in; the note's review-first items lead); **quick listening** of every unit item in rotating voices; up to 8 due typing/reading cards; **situations** (a scene in English, say something that fits: checked against the lesson's listed answers first, and only if none match, Haiku judges whether it still fits, about $0.0001 each; without the tutor, only the list counts); the natural-speed lines; the dialogue, the learner's lines, then the **other speakers' lines** (swap roles); the conversation (8 turns, like other lessons: 12 ran out of things to say with unit 1's phrases); and the **can-do check**, where the learner rates each of the unit's statements yes / mostly / not yet. The ratings go into the stats, and the unit report compares them with the numbers.

**Session length.** 30-45 minutes. Accuracy and latency are logged per step with timestamps, so tiredness within a session shows up in the data. Lessons 3-5 (26-37 minutes) showed no drop from the first third to the last, so the learner chose up to 45 minutes, with extra time going to review, speaking and texting rather than more new items; up to an hour may follow if the data holds. There's no automatic early stop yet. The research found no proven ideal length; daily spaced practice matters more, and attention lapses grow over a session but vary a lot by person.

## 5. Answer checking

Pipeline from expected text plus learner response (transcript or typed):

1. **Normalise:** lowercase; strip punctuation, ¡¿ and accents. For typed answers, a missing or wrong accent still counts as **correct**, with a short note showing the accented spelling (decided 2026-12-16). So does n typed for ñ, since most keyboards lack it ("manana" → correct, note shows "mañana"; decided 2026-12-21). Said aloud, ñ still counts.
2. **Exact or accepted:** match against `es` and `accept[]` → **correct**.
3. **Phonetic match** for spoken answers. Spanish normalisations that sound alike: b/v; ll/y; c(e,i)/z/s; silent h; Venezuelan s-aspiration (final or pre-consonant s optional); -ado/-ao. A match here → **correct**.
4. **Near-miss:** token edit distance ≤ 1, or character similarity ≥ 0.8 → **near_miss**, with the differing tokens marked.
5. No speech or low no-speech confidence → **unclear** (ask again; not counted).
6. Otherwise → **wrong**.
7. **Pronunciation** (when Azure is available): accuracy, fluency and completeness against the expected text. It affects the rating (Easy) and feedback, never correct/wrong alone.
   **Per sound** (built 2026-12-21): Azure scores each sound of a Spanish word but doesn't name it, so `langtutor/speech/sounds.py` splits the word into sounds from its spelling (matched Azure's count on all 157 scored words checked). A sound is marked weak when it scores at least 30 below the teacher's clip on the same sound; a syllable-final s is never marked, since Venezuelans soften it. The weakest gets a tip from the language profile (`pronunciation.tips`). Per-sound scores are logged with each answer, so review reports can show which sounds stay weak across many answers; single scores are noisy and are shown as hints, not grades.
   **Sound-alikes** (built 2026-12-23): when a spoken answer is marked wrong but what speech recognition wrote has the same consonant skeleton as the answer, in coarse sound classes ("Cevery", "Savary" for "chévere"; "Pedro" for "pero"), the pronunciation score decides: overall at least 90 and every word at least 70 counts as correct, with a note that recognition misspelled it. Otherwise it stays a miss, but the sound breakdown is shown so the learner sees why. Recall tests memory; a recognizer's spelling shouldn't turn a remembered, well-said word into a miss. Real mix-ups ("¿qué pasa?" for "¿qué más?") don't match and aren't rescued.

**Hearing spoken answers** (`langtutor/engine/listening.py`, decided 2026-12-16): transcribe without a hint and check. If that isn't correct, transcribe again with the expected text as a Whisper prompt, drop low-confidence words from its end, and accept it only if it checks correct; otherwise keep the first verdict. Tested on real audio: the hint rescues slang ("¡Épale, chamo!") but never hid a wrong or nearly-right answer ("buenos tardes" stayed a near miss); it can add made-up endings ("¡Gracias!", "N."), which the second-chance design and tail trimming neutralise. Whisper decides *what* was said; Azure only grades *how*, because its transcript is steered by the reference text.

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

## 8. UI events (for the frontend; plain HTTP for the engine phases, WebSocket once the LLM streams)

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

## 9. Decisions log

Decided 2026-12-16:
- explicit item ids
- four facets (`recognize`, `produce`, `write`, `read`) plus a texting exercise
- lesson 1's review time goes to extra listen and say rounds
- accents don't make a typed answer wrong
- ratings as in section 3
- 30-45-minute sessions with within-session accuracy and latency logged; length reviewed from that data (no drop-off seen in lessons 3-5)

No open points remain; new ones go in OPEN_QUESTIONS.md.
