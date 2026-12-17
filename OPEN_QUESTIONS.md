# Open Questions

Decisions still to make. When one is settled, move it to **Decided** at the bottom
with the date and the reason, and remove it from above.

## Waiting on Azure

The Terraform stack in `infra/` is ready (`terraform plan` is clean) but hasn't been applied.
Once the key is in `.env`, test the following.

### Do the es-VE voices sound Venezuelan?
- Candidates: `es-VE-PaolaNeural` (teacher) and `es-VE-SebastianNeural` (partner), plus the 14-voice Caribbean / Latin American listening pool in `languages/es-VE.yaml`.
- Risk: they may sound like neutral newsreaders. **Needs a listening test.**
- **Listening test 1 (2026-12-16)**, all 14 pool voices, sentence with "estoy", "pues", "cansado":
  - **No voice softens the s** (no *ehtoy*, *pueh*), the Caribbean voices included.
  - **Both Colombian voices (Salomé, Gonzalo) say *cansao*** on their own. Useful for the -ado → -ao unit.
  - Learner had no problems with any of the 14 voices, so Paola and Sebastián stay as teacher and partner.

### What does pronunciation assessment give us for Spanish?
First test (2026-12-16), es-MX on the F0 free tier with `python -m langtutor.assess`, using an earlier learner recording:
- **It works on F0**, so it's not a separate paid add-on at this level. It probably counts against the 5 free speech-to-text hours per month.
- **Returns:** overall pronunciation, accuracy, fluency and completeness (0–100); a score per word with an error type (Mispronunciation, Omission, Insertion); a score and timing for each **syllable** and **phoneme**. Phoneme and syllable **names are empty**, as the docs said.
- The phoneme scores are in order, so they can be matched to letters roughly (e.g. "Gabriel": g 33 … l 30).
- **Live tests (2026-12-16), "Hola, buenos días":**
  - The learner's normal attempts scored 86–90; **Paola (native es-VE TTS) scored 90**.
  - Silence was scored 0 (every word an Omission). Wrong word order scored 3 (Insertion and Omission).
  - A deliberately accented attempt dropped to 78. Word scores barely moved, but **individual sounds fell to 35–62**.
  - "Hola" scores about 70 **for everyone, Paola included**: a quirk of the es-MX model.
  - Word scores seem to top out around 91–97. The signal is in the **weakest sound**, not the word score.
- **Venezuelan sounds under es-MX scoring (Paola, standard vs respelled):** the recognised text is identical and the overall score barely changes (82 vs 81). The aspirated s is docked **at the sound level only**: "estoy" sounds 41/38, "pues" final s 49. *Cansao* isn't penalised.
- **Native speaker vs TTS (2026-12-16), same sentence:** a native Venezuelan voice note scored **70** overall and Paola **74**. **"chamo" scored ~40 and was marked "Mispronunciation" for both**: the es-MX model doesn't know the word. Natural pauses pulled the native speaker's fluency down to 58, so fluency should weigh little.
- **Implication:** don't use fixed thresholds. **Compare the learner with a native reference** for the same item (score the cached teacher audio once), at overall and per-sound level. This also handles items taught in Venezuelan form, if the reference is the respelled audio.

### How to produce Venezuelan sound features
Course v2 introduces one Venezuelan sound feature per unit, from unit 2 on (s → h in "ehtá", "cansao", "pa'", "to'o"...). Standard TTS voices read standard Spanish, so they probably won't produce these.
- Options:
  - **Respelled text works (2026-12-16).** Typing "ehtoy, cansao, pueh" made Paola say them naturally. IPA `<phoneme>` tags gave robotic endings, so don't use them.
  - Plan: lesson items keep the standard spelling for display and get an optional field with the respelled text for audio. Still to check: other voices, and features beyond s and -ado (pa', to'o).
  - **Reality check (2026-12-16, a native Venezuelan speaker's voice note):** she kept **more of the s** than Paola's respelled clip. Respelling removes the s every time, but real s-weakening varies with speed, register, speaker and position. So **use respelled audio in only some repetitions**, mixed with standard ones, and teach the learner to *recognise* the weakened s rather than produce it.
  - real recordings of Venezuelan speakers
  - a voice cloned locally from Venezuelan audio (e.g. Qwen3-TTS, Apache 2.0)
- **Needed by:** lesson 7.

## Speech-to-text

### Which Whisper model?
- **A.** `large-v3`: OpenAI's standard model.
- **B.** `whisper-large-v3-turbo-latam`: fine-tuned on Latin American speech; already converted into `models/`.
- **Findings so far:**
  - On the learner's real mic, both models transcribed every clip correctly, including single words. Synthetic Piper clips had failed on single words, so those failures were Piper's pronunciation, not Whisper's.
  - B is 2–3× faster. It writes closer to what was literally said, which is good for feedback. It's poor at telling which language was spoken (it almost always says Spanish).
  - A detects the language well. It tends to "tidy up" wrong or accented speech into correct Spanish, and when forced to the wrong language it translates instead of failing.
  - Once on synthetic audio, B made up a trailing phrase ("¡Gracias por ver el video!"). It hasn't happened on real speech yet.
- Per-word confidence isn't a reliable pronunciation grade; Azure's reference-text scoring is used for that.
- **First native Venezuelan recording (2026-12-16, a 12 s voice note of the test sentence):** both models got everything right **except the slang**: "¡Épale, chamo!" → A: "¡Epa, lechamo!", B: "Epa, le echamos." B is still about 3× faster.
  - Fixes for answer checking: compare with spaces and accents removed ("epalechamo" matches), and give Whisper the expected words as a hint, at least for slang.
- **Decide by:** a few more native clips. Possible split: B for learner answers, A for language detection.

### How to check spoken answers
- The engine knows the expected answer, so compare the transcript with it rather than trusting Whisper alone. The checking pipeline is in `docs/engine_design.md`.
- Open: whether to give Whisper the expected words as a hint (`initial_prompt` / hotwords). That helps with short words and slang (both models failed on "épale, chamo" without one), but could make wrong answers look right. Test: hint on, then say a wrong answer and check it isn't "corrected".

## Scheduled reviews

- **Session length (after 1–2 weeks of lessons):** check the logged accuracy and latency within sessions. If performance holds up at 30 minutes, consider longer sessions.
- **Speed-based Easy (after 2 weeks):** turn on "faster than your usual time" once there's enough latency data, and check the native-reference pronunciation thresholds against real logs.

## Curriculum

- **Learner to review** `courses/es-VE/course.yaml`, especially the unit order and pace. Lessons 1–6 are written in detail.
- Dialogues use `{name}` for the learner's name. Where does the app get it from: a setting, or asked on first run?
- A few of the 147 most common Spanish words aren't planned yet: han, estado, mundo, les, mas, sea, hecho, sólo, contra, gobierno, forma, sido.

## App (deferred until the engine exists)

- **Hosting:**
  - self-host from this machine: keeps the 4090 for Whisper at $0. `localhost` works on this machine; `tailscale serve` gives free HTTPS to the phone and tablet.
  - or Azure (Static Web Apps + Functions + SignalR free tiers). This can't use the GPU, so speech-to-text would move to Azure Speech.
  - Leaning towards self-hosting.
- **Frontend:** React + TypeScript, phone and tablet friendly.
- **Voice input:** listen while an answer field has focus (stop on silence), tap-to-talk on touch screens, typing always available. iOS needs a tap before it plays audio.
- **LLM:** leaning towards **Claude Haiku 5.5** ($0.10 / $0.50 per million input / output tokens, estimated at 1–3¢ per session). It sits behind an interface so it can be swapped.

---

## Decided

| Date | Decision | Why |
|---|---|---|
| 2026-11-28 | Conda env `langtutor`, conda-forge only, Python 3.12 | User preference; ML libraries lag behind newer Python versions |
| 2026-11-28 | Target: Venezuelan Spanish first, then Mexican / Latin American; not Spain | Learner's goal |
| 2026-11-28 | Speech-to-text: faster-whisper, run locally on the GPU (Parakeet set aside) | Strong Spanish accuracy, word timestamps, fast on a 4090 |
| 2026-11-29 | Learner level: beginner | Stated by learner |
| 2026-11-29 | Product: interactive, class-style course that follows a lesson plan, in a web browser | Learner wants structured, interactive lessons; the browser handles mic, audio and text well |
| 2026-11-29 | 30 minutes a day, planned over 90 days (about 45 hours) | Learner's schedule |
| 2026-11-29 | Budget: $5–10 a month for LLM and Azure Speech together | Learner's limit |
| 2026-11-29 | STT and TTS behind swappable interfaces; a language profile picks models and voices, so a new language needs only a profile and a course | Keeps the system language-agnostic |
| 2026-11-29 | Curriculum in YAML: `course.yaml` outline plus one file per lesson. Written once, reviewed after each unit (every 6 lessons), with later units detailed at review time. Drafted in Claude Code, not through the API | Editable by hand, easy to load, adapts to progress, no API cost |
| 2026-11-30 | Course v2 applies 7 research-based changes: high-frequency core words, one Venezuelan sound feature per unit, 14-voice listening pool, listen-first and recall-first session template, prompt-then-model feedback, daily connected-speech practice, goal-driven tasks from unit 4 | Evidence in `docs/teaching_research.md` |
| 2026-12-01 | Users: just the learner (no sharing, no accounts) | Sharing isn't realistic; simplifies auth and budget |
| 2026-12-01 | Session architecture: **lesson engine + LLM with tools**. The engine runs fixed-answer drills and owns the data (items, FSRS review schedule, audio); the LLM handles near-misses, questions, role-plays and conversation through engine tools | Exact and debuggable where answers are fixed; flexible where judgement is needed |
| 2026-12-11 | Speech roles: **Whisper** transcribes everything the learner says; **Azure** scores pronunciation on scripted drills only (where the target text is known) and provides the voices (Piper as local fallback). Lesson audio is cached | Whisper is free and unlimited; Azure's free speech-to-text hours are capped; pronunciation scoring needs a reference text anyway |
| 2026-12-11 | Azure resources in Terraform (`infra/`): resource group, Speech on the F0 free tier in Central US, $5 monthly budget alert | Reproducible; F0's hard caps protect the budget; Central US is nearest to the learner and has every Speech feature we use |
| 2026-12-12 | Terraform runs locally only, with local state; no CI plan/apply | Single user; remote state and CI add cost and setup for no benefit |
| 2026-12-12 | Code is public on GitHub (`gsemonis/Language_Tutor`), with commits authored under the GitHub noreply email | Will be used as a demo; keeps the personal email private |
| 2026-12-14 | Backend: **Python** (FastAPI, WebSockets for live updates); frontend React + TypeScript | The speech stack (Whisper, Piper) is Python-only, so one language and one process; learner knows Python well enough; SignalR isn't needed for a single local user |
| 2026-12-16 | Voices: Paola (teacher) and Sebastián (partner), plus all 14 voices in the listening pool | Learner listening test: no problems with any voice |
| 2026-12-16 | Engine: explicit item ids with a validator; three facets per item (recognize, produce, **write**: typed like a text message, unlocked after the first successful spoken produce); lesson 1's review time goes to extra listen and say rounds; missing accents in typed answers count as correct, with a note | Progress survives course edits; the learner texts in Spanish daily; speaking stays first; accents don't change how a word sounds |
| 2026-12-16 | Ratings: Again = wrong (repeated in the same session until correct once); Hard = correct only after a hint or retry; Good = correct first try; Easy = correct, faster than the learner's own usual time (logged only for the first 2 weeks), with pronunciation close to the native reference | FSRS works well with mostly Again/Good; Hard is objective rather than judged; speed and pronunciation are compared with the learner's own data and a native reference, not fixed numbers |
| 2026-12-16 | Reading: a fourth facet, `read` (Spanish text → meaning, unlocked after the first successful `write`), plus a texting exercise in each drill phase (read a realistic message, type a reply) | Written and spoken forms are only partly linked; the learner texts daily; the exercise practises both in context |
| 2026-12-16 | Sessions stay at 30 minutes, with per-step accuracy and latency logged; review after 1–2 weeks and lengthen if still going strong | No proven ideal length; decide from the learner's own data |
