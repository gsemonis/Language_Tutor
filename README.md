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
conda activate langtutor
```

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

## Tech decisions

### Speech-to-text: Whisper via faster-whisper

We run [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Whisper on
CTranslate2) locally on the GPU.

Two models are candidates:

| Model | Notes |
|---|---|
| `large-v3` (OpenAI) | Strong general Spanish, well tested, word-level timestamps |
| [`whisper-large-v3-turbo-latam`](https://huggingface.co/marianbasti/whisper-large-v3-turbo-latam) | Fine-tuned on Latin American Common Voice with Spain-accented clips removed. Its author reports word error rate falling from about 15% to about 8% (not independently verified). It must be converted to CTranslate2 format. |

**Still open:** pick between them by testing both on real Venezuelan and
Mexican audio. There is no published benchmark for Venezuelan or Caribbean
Spanish.

Known caveats:

- **Standard spelling.** Caribbean speech features (aspirated or dropped *s*,
  *-ado* → *-ao*, *para* → *pa'*) come out in standard written form. That helps
  with reading, but the tutor will need to teach these sound patterns explicitly.
- **Learner speech.** Whisper tends to quietly correct grammar mistakes and fill
  in expected words. When it transcribes the learner, this can hide the very
  errors we want to give feedback on. Decoding settings help, and fine-grained
  pronunciation feedback would need a separate phoneme-level model.

## Status

Early setup. The environment and speech-to-text engine are in place.
Still to decide:

- What the pipeline produces (listening lessons, processing real media,
  speaking practice, flashcards)
- Text-to-speech engine and voices (Venezuelan / Latin American)
- LLM for lesson writing and tutoring
- Interface (CLI, web app, or both)
