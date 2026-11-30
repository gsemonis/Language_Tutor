# Open Questions

Decisions still to make. When one is settled, move it to **Decided** at the bottom
with the date and the reason (or record it in the README if it's a major tech choice).

## Speech-to-text

### Which Whisper model?
- **A.** `large-v3`: OpenAI's standard model, well tested
- **B.** `whisper-large-v3-turbo-latam`: fine-tuned on Latin American speech, Spain-accented clips removed; the author's own results look better
- **Decide by:** running both on real Venezuelan and Mexican audio, plus a recording of the learner. Needs test clips.
- Both are now available. B is converted to `models/whisper-large-v3-turbo-latam` (float16) by `env/convert_latam_model.sh`.
- **First comparison (2026-11-29, synthetic Piper clips):**
  - *Clean Spanish:* both perfect. B is about 2–3× faster (about 0.25 s against 0.5–0.7 s).
  - *Language detection:* B nearly always says Spanish (accented and mixed clips: es 1.00; English: es 0.79). It lost most of its ability to tell languages apart, so use A, or the lesson's expected language, for detection.
  - *English audio forced to `es`:* A **translated** it into Spanish. B wrote the **English that was actually said**, which is better for learner feedback.
  - *Spanish read by an English voice:* A tidied it up into perfect Spanish. B wrote roughly what it heard ("Buenas Díaz, Milamo Carlos y Cuero en Café Conlech"). B exposes pronunciation errors that A hides.
  - *Mixed en/es:* A was correct. B was correct but then **made up** "¡Gracias por ver el video!", a typical Whisper error learned from YouTube-style training data.
  - *Short "Hola":* both failed ("dólar" / "Tolag").
- **Tentative:** they may be good at different jobs. A could handle language detection and native-speaker media; B could listen to the learner (closer to literal) if its made-up endings can be suppressed. Native Venezuelan audio still untested.

## Speaking practice

### How does the tutor "hear" the learner?
Whisper tends to correct grammar mistakes and fill in expected words, which can
hide the errors we want feedback on.
- **A. Transcribe first.** Whisper text goes to the LLM. Simplest, but the transcript may hide errors.
- **B. Add a phoneme model.** It records the sounds actually spoken, without correcting them, so pronunciation is checked separately.
- **C. Open audio-language model** (e.g. Voxtral, Qwen Omni) as the listener, with Claude still planning lessons.
- **B is now likely: Azure Pronunciation Assessment** (the learner is getting access).
  - Spanish locales supported: **es-MX and es-ES only** (no es-VE). Use **es-MX** as the closest to Venezuelan.
  - Phoneme granularity is a documented option, but the docs don't clearly say whether Spanish returns phoneme scores. Prosody and syllable-level scores are en-US only. **Test once access arrives.**
- These can be combined, e.g. A for content and B for pronunciation.
- **Decide when:** designing speaking practice.

### How to tell which language the learner spoke, and how confident to be
First tests (2026-11-29, synthetic Piper TTS clips, large-v3) with `--lang both`, which runs es and en on the same audio:
- **Forcing the wrong language translates instead of failing.** An English clip forced to `es` came out as fluent (and wrong) Spanish with a mean word probability of 0.94, against 0.98 for `en`. Comparing confidence alone barely tells them apart.
- **Auto-detect reflects accent, not words.** Spanish spoken by the English voice was transcribed correctly in either mode, yet detected as `en` 0.90.
- **Mixed sentences work.** "I think I would like un café con leche but I am not sure" came out right whether forced to es or en. Auto-detect split it about 58% en / 40% es, and that split itself may be a useful "mixed" signal.
- **Low word probabilities may flag shaky pronunciation.** In the accented clip, *Buenos*, *me* and *y* scored 0.4 to 0.6.
- **Very short single words are unreliable.** A 0.5 s "Hola" came out as "dólar" or "Tola" (padding didn't help). "Gracias" was fine.
- **Likely approach:** the lesson knows the expected answer, so compare the transcript with the target answer rather than trusting Whisper alone. Open: whether to give Whisper the expected words as a hint (`initial_prompt` / hotwords). That would help with short words but could make wrong answers look right.
- Needs re-testing with real mic recordings of the learner.

## Text-to-speech

### Which engine and voices?
- Must sound Venezuelan first, then Mexican / Latin American. Not Spain.
- Most lesson audio (each word at normal and slow speed) can be generated once and saved, so live TTS is only needed for unscripted lines.
- **Leading candidate: Azure TTS** (we're getting Azure anyway for pronunciation scoring).
  - Has real **Venezuelan voices**: `es-VE-PaolaNeural` (F) and `es-VE-SebastianNeural` (M). There are many es-MX voices, including newer HD ones (`Ximena`, `Tristan` DragonHD) and multilingual `Dalia` / `Jorge`.
  - The free tier (F0) gives 0.5M characters per month of standard neural voices, enough for a lot of saved lesson audio at $0. HD voices aren't covered. Create the resource as **F0** to avoid charges.
  - Slow speech via SSML `<prosody rate="...">`.
  - Unknown: how Venezuelan the es-VE voices actually *sound* (they may be neutral, newsreader-style). **Needs a listening test.**
- **Local fallbacks** (free, run on the 4090), all able to clone a voice from a reference clip, which would need Venezuelan reference audio:
  - Qwen3-TTS (Apache 2.0, Spanish, Jan 2026)
  - Voxtral TTS (Mistral, strong cloning, **non-commercial** license)
  - Chatterbox Multilingual (MIT, reportedly retired Aug 2026)
  - Piper es_MX (fast, robotic; used only for test clips)

## LLM

### Which model writes lessons and runs tutoring?
- Claude API, a local model, or both
- **Budget (2026-11-29):** $5–10 a month in total, shared between LLM API credits and Azure Speech.
  For scale: Claude Haiku 5.5 costs $0.10 / $0.50 per million input/output tokens, and Opus 5.5 costs $4 / $20.
- Where API keys live (a `.env` file is already set up and ignored by git)

## Product scope

Direction (2026-11-29): an **interactive course structured like a Spanish class**.
The tutor follows a lesson plan, introduces a small set of words and phrases per
lesson with their meaning and audio, and the learner practices aloud.
Real-media processing, flashcards etc. may come later as add-ons.

### Lesson format
- What happens in a session. Proposed flow: review → new words (5–8, normal and slow audio, repeat aloud) → drill (EN→ES spoken, ES audio→meaning) → mini-dialogue → wrap-up
- How much English to use as the language of instruction, and how it tapers off
- How progress and review (spaced repetition of past words) carry between sessions

### Research-based course changes (proposed 2026-11-30, awaiting the learner's OK)
See `docs/teaching_research.md` for the evidence.
1. **Frequency check:** compare every item against a Spanish frequency list; add core function words (que, pero, porque, también, entonces...); limit low-frequency cultural words.
2. **Spread out Venezuelan sounds:** introduce s-aspiration, -ado → -ao and pa' gradually from unit 2 instead of only in unit 14.
3. **Many voices:** rotate several Spanish voices (es-VE, es-MX, other Caribbean if available) instead of a single teacher voice.
4. **Session order:** listen several times before speaking; reviews are recall-first (attempt, then the answer).
5. **Feedback policy:** prompt the learner to self-correct first, then give the correct model; keep grammar notes brief.
6. **Daily connected-speech work:** 2–3 minutes of natural-speed phrase decoding or dictation from lesson 1.
7. **Tasks over scripts:** from about unit 4, dialogues become goal-driven role-plays run by the tutor.

### Curriculum
- **Draft exists:** `courses/es-VE/course.yaml` (15 units × 6 lessons = 90 days) and detailed lessons 1–6 in `courses/es-VE/lessons/`. **Learner to review**, especially the unit order and pace.
- Lesson files use `{name}` in dialogues for the learner's name. Where does the app get the name from?
- **Round-trip test (2026-11-29):** every unit-1 item and dialogue line was spoken with Piper, then transcribed with Whisper large-v3. 36 of 182 clips didn't match, almost all **single short words**: hola → "Tola", sí → "Sir", tú → "Tol", soy → "Sol", pana → "Lana", usted → "ustedes". Can't yet tell how much is Piper's pronunciation and how much is Whisper.
  - Implication: checking a one-word spoken answer by exact text match will often fail wrongly. Options: fuzzy or phonetic matching against the expected answer; Azure pronunciation assessment, which scores speech **against a given reference text** and is built for this; or practising words inside short phrases ("¡Hola, Ana!") rather than alone.

## Multi-language support

### How much to build for other languages now?
- Spanish only for now, but keep language-specific settings (models, voices, vocabulary) configurable. How far to go up front?

---

## Decided

| Date | Decision | Why |
|---|---|---|
| 2026-11-28 | Conda env `langtutor`, conda-forge only, Python 3.12 | User preference; ML libraries lag behind newer Python versions |
| 2026-11-28 | Target: Venezuelan Spanish first, then Mexican / Latin American | Learner's goal |
| 2026-11-28 | Speech-to-text engine: faster-whisper, run locally on the GPU | Strong Spanish accuracy, word timestamps, fast on a 4090 |
| 2026-11-28 | Parakeet set aside for now | Focus on Whisper first |
| 2026-11-29 | Learner level: beginner | Stated by learner |
| 2026-11-29 | Main product: interactive, class-style course with a lesson plan | Learner wants structured, interactive lessons over media processing |
| 2026-11-29 | Interface: local web app in the browser | Handles mic and audio well, can show words on screen |
| 2026-11-29 | Curriculum: LLM writes the lesson plan once and saves it to files; the plan is reviewed and adjusted every few lessons based on progress | Keeps lessons in order and consistent; the plan can still change to fit how the learner is doing |
| 2026-11-29 | Session length: 30 minutes a day (replaces 15–30) | Learner's schedule; plan for 90 days, about 45 hours |
| 2026-11-29 | Budget: $5–10 a month for LLM and Azure Speech together | Learner's limit |
| 2026-11-29 | STT and TTS sit behind swappable interfaces; a language profile picks models and voices, so switching languages only needs a new profile and course | Keeps the system language-agnostic |
| 2026-11-29 | Curriculum format: YAML. `course.yaml` holds the outline; one file per lesson | Readable and editable by hand, and easy for code to load |
| 2026-11-29 | Plan review cadence: after each unit (every 6 lessons); later units are detailed at review time | Lets the plan adapt to progress; matches "review every few lessons" |
| 2026-11-29 | Course drafted in-session by Claude Code rather than through the API | No cost against the $5–10 monthly budget |
