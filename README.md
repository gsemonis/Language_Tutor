# Language Tutor

A personal pipeline for learning to **understand and speak spoken Spanish**.
It starts with Spanish but is meant to support other languages later, so
language-specific choices (models, voices, vocabulary) should stay configurable
instead of being hard-coded.

## Target variety

The focus is the Spanish of the Americas:

1. **Venezuelan Spanish** (first priority)
2. **Mexican and other Latin American Spanish**

European (Spain) Spanish is not a goal. This affects model choice, TTS voices,
vocabulary and slang (*ustedes* rather than *vosotros*, *chamo*, *pana*, *vaina*, ...).

## Setup

Requirements: Linux, [conda](https://docs.conda.io/) (Miniconda is fine), and an
NVIDIA GPU with a current driver. A system CUDA toolkit is **not** needed: the
CUDA 12 runtime libraries are installed with pip inside the env.

```bash
conda env create -f environment.yml   # creates the `langtutor` env
./env/install_hooks.sh                # puts the pip CUDA libs on LD_LIBRARY_PATH on activation
./env/download_piper_voices.sh       # local fallback TTS voices (~130 MB)
conda activate langtutor
cp .env.example .env                  # or fill it from Terraform (see below)
```

### Azure resources (Terraform)

The Azure Speech resource and a budget alert are defined in [infra/](infra/).
Requires [Terraform](https://developer.hashicorp.com/terraform/install) and the
[Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli).

```bash
az login
cd infra
cp terraform.tfvars.example terraform.tfvars   # subscription ID, alert email, budget start month
terraform init
terraform apply
./write_env.sh                                 # writes the key and region into ../.env
```

This creates:

- the resource group `rg-langtutor`
- an Azure AI Speech resource on the **F0** free tier, in Central US by default. F0 has hard monthly limits, so requests fail rather than bill you. Only one F0 Speech resource is allowed per subscription.
- a monthly budget (default $5) that emails at 50% and 100% of actual spend, and at 100% of forecast spend. Budgets only send alerts; they never stop spending.

State is stored locally and git-ignored, because it holds the Speech key in plain text.

To pick up later changes to `environment.yml`:

```bash
conda env update -f environment.yml --prune
```

Environment conventions:

- Packages come from **conda-forge only** (`nodefaults`). Python is pinned to **3.12**
  because ML and speech libraries lag behind the newest Python releases.
- Conda handles Python, ffmpeg and system libraries. ML packages are installed with
  pip and listed in the `pip:` section of `environment.yml`.
- Secrets such as API keys go in a `.env` file, which git ignores.

## Trying speech-to-text

```bash
conda activate langtutor
python -m langtutor.transcribe clip.wav --lang es      # es, en, auto, or both
python -m langtutor.transcribe --record 5 --lang both  # record 5 s from the mic
python -m langtutor.transcribe --list-devices          # find your mic's device index
```

To try the Latin American model, convert it once with `./env/convert_latam_model.sh`
(it uses a temporary env and writes about 1.6 GB to `models/`), then pass
`--model models/whisper-large-v3-turbo-latam`.

The first run downloads Whisper `large-v3` (about 3 GB) into `~/.cache/huggingface/`.
The tool prints each word with Whisper's confidence. With `--lang both` it shows
a Spanish and an English transcript side by side. Mic recordings are saved to
`output/recordings/`, which git ignores.

## Trying text-to-speech

```bash
python -m langtutor.speak "Buenos días, chamo. ¿Qué más?" --play
python -m langtutor.speak "Buenos días" --slow --play
python -m langtutor.speak "Good morning" --role english --play
```

Engines are tried in the profile's order: Azure first (if `.env` has a key),
then local Piper. Every clip is cached in `cache/tts/`, so lesson audio is
generated only once.

## Trying pronunciation scoring

```bash
python -m langtutor.assess "Hola, buenos días" --record 4   # say the text when prompted
python -m langtutor.assess "Me llamo Ana" clip.wav
```

Azure scores the recording against the given text: overall, per word and per
sound. The full Azure response is saved next to the audio as `.assessment.json`.

## Lesson engine (in progress)

`langtutor/engine/` holds the lesson engine, built and tested without a UI so far:

- `course.py`: loads `course.yaml` and the lesson files; validates item ids
- `checking.py`: checks an answer against the expected Spanish (exact, accepted
  forms, Venezuelan sound equivalences, near misses)
- `rating.py`: turns what happened into a review rating (Again / Hard / Good / Easy)
- `scheduler.py`: FSRS review scheduling per item facet (recognize, produce,
  write, read), including unlocking typing and reading
- `store.py`: progress in SQLite at `data/langtutor.db` (git-ignored)

```bash
python tools/check_course.py   # validate item ids and references
python -m pytest               # run the tests
```

Every lesson item needs a unique `id` (lowercase words joined by `-`, quoted,
e.g. `id: "buenos-dias"`). Progress is stored against it, so fix typos in `es`
freely but never change an id.

## How languages plug in

Speech code talks to two interfaces in `langtutor/speech/base.py`,
`SpeechToText` and `TextToSpeech`. A **language profile**
(`languages/es-VE.yaml`) picks the engines, models, voices per role
(teacher, partner, english, a pool of listening voices) and the
pronunciation-assessment locale. Adding a
language means adding a profile and a course under `courses/`, with no code changes.

## Course

`courses/es-VE/course.yaml` outlines a 90-day course: 15 units of 6 lessons,
30 minutes a day, where lesson 6 of each unit is a review. Detailed lesson files
(new words and phrases, a dialogue, pronunciation and culture notes) are in
`courses/es-VE/lessons/`. Units are detailed one at a time, at each unit review.

The design follows language-learning research; see
[docs/teaching_research.md](docs/teaching_research.md). Check vocabulary
frequency with `python tools/check_frequency.py`.

## Design docs

- [docs/teaching_research.md](docs/teaching_research.md): research behind the course design
- [docs/engine_design.md](docs/engine_design.md): lesson engine, FSRS review, answer checking, LLM tools

## Tech decisions

### Who does what

| Job | Engine | Where |
|---|---|---|
| Speech-to-text (everything the learner says) | Whisper via faster-whisper | Local GPU |
| Pronunciation scoring (scripted "say this" drills) | Azure pronunciation assessment, es-MX | Azure Speech, F0 tier |
| Text-to-speech (teacher, partner, listening voices) | Azure neural voices (es-VE and other Latin American voices); Piper as local fallback | Azure / local |
| Lesson flow, review scheduling, answer checking | Lesson engine (not built yet) | Local |
| Feedback, questions, role-plays, conversation | LLM with engine tools (leaning towards Claude Haiku 5.5) | API |

### Speech-to-text: Whisper via faster-whisper

We run [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Whisper on
CTranslate2) locally on the GPU.

Two models are candidates:

| Model | Notes |
|---|---|
| `large-v3` (OpenAI) | Strong general Spanish, well tested, word-level timestamps |
| [`whisper-large-v3-turbo-latam`](https://huggingface.co/marianbasti/whisper-large-v3-turbo-latam) | Fine-tuned on Latin American Common Voice with Spain-accented clips removed. Its author reports word error rate falling from about 15% to about 8% (not independently verified). It must be converted to CTranslate2 format. |

**Still open:** both transcribe the learner's real speech correctly so far. The
choice needs more learner recordings and some native Venezuelan audio; there is
no published benchmark for Venezuelan or Caribbean Spanish.

Known caveats:

- **Standard spelling.** Caribbean speech features (aspirated or dropped *s*,
  *-ado* → *-ao*, *para* → *pa'*) come out in standard written form. That helps
  with reading, but the tutor will need to teach these sound patterns explicitly.
- **Learner speech.** Whisper tends to quietly correct grammar mistakes and fill
  in expected words. When it transcribes the learner, this can hide the very
  errors we want to give feedback on. So spoken answers are checked against the
  expected answer, and pronunciation is scored separately by Azure.

## Status

- **Working:** conda environment; Whisper speech-to-text on the GPU (tested with
  a real mic); Piper text-to-speech; the `transcribe` and `speak` command-line tools.
- **Written, not yet run:** Azure Speech via Terraform (`infra/`); the Azure TTS
  client (untested without a key).
- **Drafted:** the 90-day course outline with unit 1 (lessons 1–6) in detail;
  the lesson engine design (`docs/engine_design.md`).
- **In progress:** the lesson engine (content loading, answer checking, ratings,
  review scheduling and storage are done and tested; the session flow is next).
- **Not started:** the LLM tutor, the web app.

Open decisions are tracked in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).
