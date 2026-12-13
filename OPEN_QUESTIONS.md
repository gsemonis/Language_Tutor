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
- **First real learner tests (2026-11-30, learner's own mic):** both models transcribed every clip correctly, including single words.
  - "Hola, buenos días. Me llamo Gabriel.": large-v3 mean 0.87 ("días" 0.39); LatAm 0.94 ("días" 1.00).
  - "Hola" alone: large-v3 0.71, LatAm 0.60. "Sí" alone: large-v3 0.54, LatAm 0.99.
  - **So the synthetic single-word failures were mostly Piper's pronunciation, not Whisper.**
  - Per-word confidence varies a lot between models on the same audio, so it's not a reliable pronunciation grade. Use reference-text scoring (Azure) for that.
  - No hallucinated endings from LatAm on real speech so far. Still too few samples to choose a model.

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
  - Update (2026-12-11, Microsoft Learn): pronunciation assessment "is available in all speech-to-text regions", including Central US. Per a summary of the how-to page (not read verbatim), non-en-US locales get **a score per phoneme but not the phoneme's name**. So we'd learn that a sound was weak, but not which sound it was heard as.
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
- **Leaning (2026-12-01): Claude Haiku 5.5** for live sessions. Estimated at roughly 1–2¢ per session (to be measured).
- Heavy, rare jobs (writing a unit, unit reviews) can be done in Claude Code at no API cost, or with a larger model if needed.
- The lesson engine is plain code; the LLM handles near-miss feedback, learner questions, role-play tasks, free conversation and plan adjustments. It sits behind an interface, so a local model can be swapped in later.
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

### How to produce authentic Venezuelan sound features
Course v2 introduces one Venezuelan sound feature per unit (s → h in "ehtá", "cansao", "pa'", "to'o"...).
Standard TTS voices probably *won't* produce these: they read standard Spanish.
- Options: Azure SSML `<phoneme alphabet="ipa">` to force the sounds (test once Azure works); real recordings of Venezuelan speakers; a voice cloned from Venezuelan audio (Qwen3-TTS).
- This is where native Venezuelan audio (podcasts, YouTube) becomes useful again.
- **Needed by:** unit 2 (lesson 7).

### Curriculum
- **Draft exists:** `courses/es-VE/course.yaml` (15 units × 6 lessons = 90 days) and detailed lessons 1–6 in `courses/es-VE/lessons/`. **Learner to review**, especially the unit order and pace.
- Lesson files use `{name}` in dialogues for the learner's name. Where does the app get the name from?
- **Round-trip test (2026-11-29):** every unit-1 item and dialogue line was spoken with Piper, then transcribed with Whisper large-v3. 36 of 182 clips didn't match, almost all **single short words**: hola → "Tola", sí → "Sir", tú → "Tol", soy → "Sol", pana → "Lana", usted → "ustedes". Can't yet tell how much is Piper's pronunciation and how much is Whisper.
  - Implication: checking a one-word spoken answer by exact text match will often fail wrongly. Options: fuzzy or phonetic matching against the expected answer; Azure pronunciation assessment, which scores speech **against a given reference text** and is built for this; or practising words inside short phrases ("¡Hola, Ana!") rather than alone.

## Architecture and hosting (raised 2026-11-30)

The learner wants to host it on Azure as a web app, usable from phone or tablet and shareable with a second person.
- **Hosting in Azure rules out local GPU Whisper.** GPU hosting is far over budget, so the hosted app uses **Azure Speech** for speech-to-text and pronunciation scoring. The browser can stream mic audio straight to Azure Speech with a short-lived token from the backend.
- **Backend language:** .NET (learner has 15 years of experience; Azure Speech SDK, SignalR and the Anthropic C# SDK are all first-class) or Python (current prototype). Leaning towards **.NET**, with Python kept for offline tools (frequency check, model experiments, audio pre-generation).
- **Frontend:** React + TypeScript, responsive for phone and tablet. Mic needs HTTPS, which Azure provides. iOS needs a user gesture before playing audio.
- **Real-time:** SignalR for streaming tutor responses and session events; speech recognition itself goes browser ↔ Azure Speech.
- **Hosting shape:** Static Web Apps (free tier, built-in login) + Azure Functions (consumption) + SignalR Service (free tier) ≈ $0; or App Service B1 (simpler, about $13/month, over budget).
- **Accounts:** per-person progress needs login (Static Web Apps has built-in auth).
- **Speech cost check:** 5 free STT hours/month. Two learners with about 2.5 min of actual speech per session is about 2.5 h/month, so free. Pronunciation assessment is a paid add-on (quoted $0.30–1.32/h; verify).
- **Option: self-host from this machine** (learner's idea, 2026-11-30). This keeps the 4090 (local Whisper, Piper, maybe local LLM/TTS) at no cloud cost. Needs:
  - HTTPS: the mic requires a secure context.
  - A stable address.
  - Care about exposing a home machine.
  - Options: router port-forward plus dynamic DNS plus a reverse proxy with Let's Encrypt (e.g. Caddy); or a tunnel that opens no inbound ports (Cloudflare Tunnel, Tailscale Funnel, or Tailscale alone if only invited devices need access).
  - Hybrid is also possible: frontend on free Static Web Apps, speech or GPU work on the home machine.
  - **Cost note:** self-hosting can be **$0**. Let's Encrypt certificates are free. For a single user, Tailscale (free personal plan) gives the phone and tablet HTTPS access to this machine with no port forwarding (`tailscale serve`). On this machine itself, `localhost` already counts as secure for the mic.
  - **Status: deferred** until the rest is settled.
- **Voice input UX:** "listen while an answer field has focus" (auto-start, end on silence) plus tap-to-talk on touch screens; typing always available.

## Lesson engine design

Draft: `docs/engine_design.md` (2026-12-01), for the learner to review. Open points are listed in its section 9:
- explicit item ids
- rating thresholds
- facets per item
- what the review phase does in unit 1
- how strictly to treat accents in typed answers

Spaced repetition: **FSRS**, target retention 0.9, ratings inferred from performance (proposed).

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
| 2026-11-30 | Applied all 7 research-based course changes (course v2): core high-frequency words per unit (135 of the top 147 planned), Venezuelan sounds spread across units, 14-voice listening pool, listen-first and recall-first session template, prompt-then-model feedback policy, daily connected-speech section, goal-driven tasks from unit 4 | Evidence summarised in `docs/teaching_research.md` |
| 2026-12-01 | Users: just the learner for now (no sharing) | Sharing is unlikely to be realistic; simplifies auth and budget |
| 2026-12-01 | Session architecture: **lesson engine + LLM with tools**. The engine runs fixed-answer drill phases (listen, repeat, recall, connected speech) and owns the data (items, review schedule, saved audio). The LLM runs open-ended parts (near-misses, learner questions, role-plays, conversation, pacing) by calling engine tools (`next_review_item`, `check_answer`, `record_result`, `play_item`...) | Exact, fast and debuggable where answers are fixed; flexible where judgement is needed; LLM control can grow over time without a rewrite |
| 2026-12-11 | Azure resources defined in Terraform (`infra/`): resource group, Speech F0 resource in Central US, $5 monthly budget alert; state kept locally | Reproducible; F0 caps protect the budget; Central US is nearest to the learner and has every Speech feature we use |
