# Open Questions

Decisions still to make. When one is settled, move it to **Decided** at the bottom
with the date and the reason (or record it in the README if it's a major tech choice).

## Speech-to-text

### Which Whisper model?
- **A.** `large-v3`: OpenAI's standard model, well tested
- **B.** `whisper-large-v3-turbo-latam`: fine-tuned on Latin American speech, Spain-accented clips removed; the author's own results look better
- **Decide by:** running both on real Venezuelan and Mexican audio, plus a recording of the learner. Needs test clips.

## Speaking practice

### How does the tutor "hear" the learner?
Whisper tends to correct grammar mistakes and fill in expected words, which can
hide the errors we want feedback on.
- **A. Transcribe first.** Whisper text goes to the LLM. Simplest, but the transcript may hide errors.
- **B. Add a phoneme model.** It records the sounds actually spoken, without correcting them, so pronunciation is checked separately.
- **C. Open audio-language model** (e.g. Voxtral, Qwen Omni) as the listener, with Claude still planning lessons.
- These can be combined, e.g. A for content and B for pronunciation.
- **Decide when:** designing speaking practice.

## Text-to-speech

### Which engine and voices?
- Must sound Venezuelan first, then Mexican / Latin American. Not Spain.
- Local (runs on the 4090) or cloud?
- Would be useful: both native-speed and slowed-down speech.

## LLM

### Which model writes lessons and runs tutoring?
- Claude API, a local model, or both
- Where API keys live (a `.env` file is already set up and ignored by git)

## Product scope

### What does the pipeline produce?
- Listening lessons (made-up dialogues or stories with audio)
- Processing real media (podcasts and YouTube → transcript, translation, vocabulary)
- Speaking practice (mic → feedback / conversation)
- Flashcards / Anki export
- Which comes first?

### Interface
- CLI that produces files, a local web app, or CLI first and web later

### Learner level
- Starting point (beginner / reads but can't follow speech / intermediate), which decides lesson difficulty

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
