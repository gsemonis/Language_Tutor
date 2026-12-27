# Roadmap

Features agreed on but not built yet, and parked ideas. The short "Next" list in
CLAUDE.md sets the order of work; this file holds the design notes. Undecided
questions go in OPEN_QUESTIONS.md instead.

## Planned

### Stage tests and later stages
The course runs in 90-day stages towards the end goal (conversations with a Venezuelan
family, i.e. conversational Spanish). Each stage ends in a test of all four skills against
that stage's can-do statements (listening at natural speed, a spoken conversation with
the tutor, reading and writing a short text chat), so the next stage can be planned from
it. Stage 2 (towards A2) gets outlined before day 90. Design both nearer the time.

### Store the teacher's pronunciation scores
Each lesson re-scores the teacher's clips with Azure for comparison, about half of the
speech quota. Keep them on disk instead, keyed by text and voice.

## Parked

Ideas that don't pass the test in CLAUDE.md yet (do they help tomorrow's lesson?).

- **The app drafts units by itself** (Claude Opus or Sonnet, about $0.30-0.60 a unit, checked by
  code). For now units are drafted in Claude Code sessions with an adversarial Opus review
  (2026-12-26); revisit if that gets slow.

- An English course for Spanish speakers
- A native phone app
- Starting the tutor automatically at login
- A lesson timer
