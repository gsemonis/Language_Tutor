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

## Parked

Ideas that don't pass the test in CLAUDE.md yet (do they help tomorrow's lesson?).

- An English course for Spanish speakers
- A native phone app
- Starting the tutor automatically at login
- A "practice more" round
- A lesson timer
