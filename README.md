# Language Tutor

A personal, voice-first tutor that teaches a beginner to **understand, speak, read
and write** everyday Spanish: **Venezuelan** first, then Mexican and other Latin
American Spanish. Listening and speaking lead; reading and writing follow with the
same phrases, mostly as texting.

It runs a structured course like a class: 30 minutes a day over 90 days. Each
lesson introduces a few words and phrases with real voices, has you say them
aloud, checks your answers and pronunciation, and schedules reviews so you
remember them. An LLM tutor handles feedback, questions and conversation.
Spanish comes first, but languages are pluggable: a new language needs only a
language profile and a course.

> **Status:** early. Lessons run in the browser (listen, repeat, recall, with
> pronunciation scores and spaced review), and unit 1 is written. Reading, writing,
> dialogues and the LLM tutor come next. [CLAUDE.md](CLAUDE.md) has the goal, the
> current state and the order of work.

## Requirements

- Linux with PipeWire audio, a microphone and headphones
- [conda](https://docs.conda.io/) (Miniconda is fine)
- [Node.js](https://nodejs.org/) 20+ for building the web app
- An NVIDIA GPU with a current driver (Whisper runs locally; no CUDA toolkit needed)
- An Azure account for voices and pronunciation scoring (free tier), plus
  [Terraform](https://developer.hashicorp.com/terraform/install) and the
  [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli)

## Setup

```bash
conda env create -f environment.yml   # creates the `langtutor` env
./env/install_hooks.sh                # makes the GPU libraries load on activation
./env/download_piper_voices.sh        # local fallback voices (~130 MB)
./env/convert_latam_model.sh          # Latin American Whisper model (~1.6 GB, one-time)
conda activate langtutor
(cd web && npm install && npm run build)   # the browser app
```

Create the Azure Speech resource and write its key to `.env`:

```bash
az login
cd infra
cp terraform.tfvars.example terraform.tfvars   # subscription ID, alert email, budget start month
terraform init
terraform apply
./write_env.sh                                 # writes the key and region into ../.env
cd ..
```

This creates a Speech resource on the **free F0 tier** (it stops at the monthly
limit instead of charging) and a $5 monthly budget alert.

After pulling changes to `environment.yml`: `conda env update -f environment.yml --prune`.

## Usage

Run these from the project folder with the `langtutor` env active.

**Take a lesson** in the browser:

```bash
./start.sh        # activates the env, rebuilds the web app if needed, opens the browser
```

Ctrl+C stops it. `./start.sh` works from any terminal; the env doesn't need to be
active. (Underneath it runs `python -m langtutor.server`, on http://127.0.0.1:8000.)

**On your phone or tablet:** install [Tailscale](https://tailscale.com/) on this
computer and on the device, signed in to the same account; enable MagicDNS and
HTTPS certificates in its admin console; then run `tailscale serve --bg 8000` once.
`start.sh` prints the address. Only your own devices can reach it; don't use
`tailscale funnel`, which would put it on the public internet (the tutor has no
login of its own).

Allow the microphone when asked. Hold the button (or Space) while you speak.
Progress is saved in `data/langtutor.db`; your answers are kept in
`output/recordings/web/` for tuning the checks later.

To work on the web app with live reload, run the server and, in another
terminal, `cd web && npm run dev` (http://localhost:5173, which forwards `/api`
to the server). After changing it, `npm run build` so the server picks it up.


**Hear Spanish** (Azure voices, falling back to local Piper; audio is cached in `cache/`):

```bash
python -m langtutor.speak "Buenos días, chamo. ¿Qué más?" --play
python -m langtutor.speak "Buenos días" --slow --play
```

**Transcribe speech** (Whisper on the GPU; recordings go to `output/recordings/`):

```bash
python -m langtutor.transcribe --record 5            # record 5 s from the mic
python -m langtutor.transcribe clip.wav --lang both  # Spanish and English side by side
```

**Score pronunciation** against what you meant to say:

```bash
python -m langtutor.assess "Hola, buenos días" --record 4
```

**Check the course and run the tests:**

```bash
python tools/check_course.py     # item ids and references
python tools/check_frequency.py  # are the course words common ones?
python -m pytest
```

## The course

[courses/es-VE/course.yaml](courses/es-VE/course.yaml) outlines 15 units of 6
lessons; lesson files are in [courses/es-VE/lessons/](courses/es-VE/lessons/).
Every lesson item needs a unique, quoted `id` (e.g. `id: "buenos-dias"`).
Progress is stored against it, so text can be corrected freely but an id should
never change.

## Documentation

- [docs/architecture.md](docs/architecture.md): how the pieces fit together, code layout, tech choices
- [docs/engine_design.md](docs/engine_design.md): the lesson engine: sessions, answer checking, ratings, review scheduling
- [docs/teaching_research.md](docs/teaching_research.md): the language-learning research behind the course
- [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md): questions still open

Personal files stay out of git: `.env`, recordings in `output/`, models,
the audio cache and the progress database in `data/`.
