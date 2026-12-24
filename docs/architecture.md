# Architecture

How the pieces fit together and why. Questions still open are in
[OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md); the lesson engine is specified in
[engine_design.md](engine_design.md).

## Who does what

| Job | Engine | Where |
|---|---|---|
| Speech-to-text (everything the learner says) | Whisper via faster-whisper | Local GPU |
| Pronunciation scoring (scripted "say this" drills) | Azure pronunciation assessment, es-MX | Azure Speech, F0 tier |
| Text-to-speech (teacher, partner, listening voices) | Azure neural voices (es-VE and other Latin American voices); Piper as local fallback | Azure / local |
| Lesson flow, answer checking, ratings, review scheduling | Lesson engine (`langtutor/engine/`) | Local |
| Questions ("Ask", "Why?"), conversation, progress notes | Claude Haiku 5.5, single structured calls | Anthropic API |

Backend: Python (FastAPI) in `langtutor/server/`. Frontend: React + TypeScript
(Vite) in `web/`, phone and tablet friendly. The browser records answers
(press and hold) and uploads them; the server transcribes, checks, scores and
schedules. Everything runs over plain HTTP: the LLM tutor makes single requests
with a fixed reply shape (`langtutor/tutor/`), so there is nothing to stream.
The server warms up speech recognition and scoring at startup so the first answer
isn't slow.

Pronunciation scoring on the free tier is throttled in bursts (Azure answers
HTTP 401 after about ten quick calls), so the server spaces calls out, retries
once, and scores Paola's reference clips in the background while the learner
listens, caching them in `cache/pron_ref/`. The browser records raw audio (echo
cancellation and noise suppression off): with them on, Chrome flattened test
speech to near silence.

**Hosting: self-hosted on the learner's machine** (decided 2026-12-16), so Whisper
keeps the GPU at no cost. Remote access (phone, tablet, away from home) goes
through a VPN such as Tailscale (`tailscale serve` gives HTTPS, which the
browser mic needs) or, at most, a single forwarded port. No cloud hosting.

## Running costs

Budget: $5–10 a month in total.

- **LLM, Claude Haiku 5.5:** $0.10 / $0.50 per million input / output tokens
  (prompts up to 100K tokens). The LLM only handles near misses, questions,
  role-plays and wrap-ups, so an estimated 20–40 calls of about 5–8K tokens each
  per session come to roughly 1–3¢ a session, **about $0.50–1 a month** for daily
  lessons. To be measured once it runs.
- **Azure Speech, F0 free tier:** 0.5M text-to-speech characters and 5
  speech-to-text hours a month (pronunciation scoring runs inside those hours).
  F0 can't bill: at a limit, requests fail until next month. Expected use: about
  100–150K characters (lesson audio is cached, so each phrase is generated once)
  and 2–3 hours of scored speech. **$0.**
- **If ever moved to the paid S0 tier** (third-party figures; check Azure's
  pricing page): neural voices about $15 per 1M characters, real-time
  speech-to-text about $1 an hour, pronunciation scoring about $0.30 an hour on
  top. $20 would buy roughly 1.3M extra characters, or about 15 extra hours of
  scored speech, beyond the free amounts.

## Code layout

```
langtutor/
  speech/      speech-to-text and text-to-speech behind swappable interfaces
               (base.py), Whisper, Azure and Piper engines, Azure pronunciation
               scoring, and Speaker (voice per role, caching, engine fallback)
  engine/      lesson engine: course loading, answer checking, ratings, FSRS
               scheduling, SQLite progress store, lesson sessions (session.py)
  tutor/       the LLM tutor: Ask and Why (ask.py), the end-of-lesson
               conversation (chat.py), progress notes (notes.py), budget and
               logging (llm.py)
  server/      FastAPI web server for the browser app
  profile.py   language profile loader (languages/*.yaml)
  recordings.py  compresses the learner's recordings after each review lesson
  speak.py     command-line tool: hear a phrase in a course voice
web/           browser app (React + TypeScript, Vite)
courses/       course outline and lesson files (YAML)
languages/     language profiles: models, voices per role, pronunciation locale
tools/         course checks (item ids, word frequency)
infra/         Terraform for the Azure resources
env/           environment helper scripts (CUDA hooks, model and voice downloads)
docs/          design and research notes
tests/         pytest tests for the engine
```

## Languages are pluggable

Speech code only talks to the `SpeechToText` and `TextToSpeech` interfaces. A
language profile (`languages/es-VE.yaml`) picks the engines, models, voices per
role (teacher, partner, english, a pool of listening voices) and the
pronunciation-assessment locale. Adding a language means a new profile and a new
course, with no code changes.

## Speech-to-text: Whisper

[faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Whisper on
CTranslate2) runs locally on the GPU. **The LatAm turbo model is used**
(chosen 2026-12-16); large-v3 is the fallback:

| Model | Notes |
|---|---|
| `large-v3` (OpenAI) | Strong general Spanish, good language detection |
| [`whisper-large-v3-turbo-latam`](https://huggingface.co/marianbasti/whisper-large-v3-turbo-latam) | Fine-tuned on Latin American speech, about 3× faster, closer to what was literally said, weak at language detection. Converted with `env/convert_latam_model.sh`. |

Both transcribed the learner and a native Venezuelan speaker correctly, except
slang ("¡Épale, chamo!"), which the answer checker handles. LatAm turbo won on
speed and on showing mistakes and English as they were said; the engine knows
the expected language, so its weak language detection doesn't matter. Its known
risk is a made-up trailing phrase ("¡Gracias por ver el video!"), seen once on
synthetic audio; switch back in `languages/es-VE.yaml` if it shows up.

Caveats:

- **Standard spelling.** Caribbean speech features (weakened *s*, *-ado* → *-ao*,
  *para* → *pa'*) come out in standard written form, so the course teaches these
  sounds explicitly.
- **Learner speech.** Whisper tends to correct mistakes and fill in expected
  words. Spoken answers are therefore checked against the expected answer with
  sound-alike rules, and pronunciation is scored separately by Azure.

## Pronunciation scoring: Azure

Azure scores a recording against the expected text: overall, per word, per
syllable and per sound (Spanish gets sound scores but not sound names). The es-MX
model marks some correct Venezuelan forms and slang down (e.g. "chamo"), so the
learner is compared with a **native reference**: the teacher audio for the same
item, scored the same way.

## Venezuelan sounds in TTS

The stock voices read standard Spanish. Typing a word as it sounds ("ehtoy",
"cansao") makes them say it naturally. IPA phoneme tags sound robotic, so they
aren't used. Lesson items keep standard spelling for display and can carry a
respelled `say` text for audio, used in only some repetitions because real
speakers vary.

## Azure resources

Defined in Terraform (`infra/`) and applied locally: a resource group, a Speech
resource fixed to the F0 free tier (requests fail at the monthly limit instead
of billing), and a $5 monthly budget alert. State stays local and git-ignored
because it contains the Speech key.
