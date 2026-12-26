# Roadmap

Features agreed on but not built yet, and parked ideas. The short "Next" list in
CLAUDE.md sets the order of work; this file holds the design notes. Undecided
questions go in OPEN_QUESTIONS.md instead.

## Planned

### Syllable-by-syllable help for hard words
For words the learner keeps missing in speech (first case: chévere, where "ché" scores
well and the r and the final e don't).

- **Syllable scores after a miss:** split the word into syllables and colour each by its
  score. Azure's syllable scores are en-US only, so group its phoneme scores (which
  es-MX does return) into syllables with Spanish syllable rules in the language profile.
- **Build the word up from the end:** for example "re", then "ve-re", then "ché-ve-re",
  teacher audio before each, each scored, with the tip for the weak sound. Common
  classroom practice for hard words; research evidence is modest.
- **When:** a "Practise this word" button after a miss, and in the existing sound-practice
  step for words the progress note says keep being missed.
- **Check first:** whether Azure scores very short clips like "re" reliably. Test with
  teacher audio and the learner's existing recordings before building.

### Stage tests and later stages
The course runs in 90-day stages towards the end goal (conversations with a Venezuelan
family, i.e. conversational Spanish). Each stage ends in a test of all four skills against
that stage's can-do statements (listening at natural speed, a spoken conversation with
the tutor, reading and writing a short text chat), so the next stage can be planned from
it. Stage 2 (towards A2) gets outlined before day 90. Design both nearer the time.

### Store the teacher's pronunciation scores
Each lesson re-scores the teacher's clips with Azure for comparison, about half of the
speech quota. Keep them on disk instead, keyed by text and voice.

### "Practice more": a second short session
About 10 minutes, on demand, later in the day: the weakest and nearly-due items
recalled aloud, then a short free conversation with the tutor. Skips pronunciation
scoring to save the Azure quota. Spreading practice over two sessions beats one long
one (strong evidence). About $0.005 a round. Design after lesson 6 (agreed 2026-12-25).

## Parked

Ideas that don't pass the test in CLAUDE.md yet (do they help tomorrow's lesson?).

- **The app drafts units by itself** (Claude Opus or Sonnet, about $0.30-0.60 a unit, checked by
  code). For now units are drafted in Claude Code sessions with an adversarial Opus review
  (2026-12-26); revisit if that gets slow.

- An English course for Spanish speakers
- A native phone app
- Starting the tutor automatically at login
- A lesson timer
