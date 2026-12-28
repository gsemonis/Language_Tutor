# Open Questions

Only questions that are still open. When one is settled, record the outcome where it
belongs (code, docs/architecture.md, docs/engine_design.md or the course) and delete
it here; git history keeps the discussion.

## 1. Later reviews
- **Progress notes (lesson 12 review):** decide whether the note may change more than early reviews and one sound drill. Lesson 7 said wait: its note was partly built on misheard answers (since fixed), so judge again with a week of data.
- **Speed-based Easy (lesson 12 review):** it switches itself on after 14 days of history (about 2027-01-03). Check its thresholds, and the native-reference pronunciation thresholds, against real logs.
- **Tune FSRS to the learner's data (lesson 12 review):** 13 cards sit at difficulty 8.5-10 (2026-12-28). chévere has been right first try in 5 lessons running and is still due daily, partly from early mishearings ("Ceveret", "Savary") counted as misses and the Hard ratings after them. The learner chose not to repair cards by hand. Run the FSRS optimizer once there are about 1,000 reviews (about 700 now), leaving out misses that were clearly mishearings.
- **"con permiso" (when it comes up again):** the scorer marks the n of "con" weak in every try (4 of 4), because the learner says it as m ("compermiso"). In natural speech n before p does come out as m, so the flag is probably the scorer's; the learner chose (2026-12-26) to keep it flagged for now and practise. Look again at the recordings and scores then; "permiso" is among the hard words for the same reason.
- **Lessons up to an hour (when needed):** the learner is fine with up to an hour a day if the review load calls for it (2026-12-26). Check Azure's free speech quota first: 5 hours a month. A rough estimate from the recordings puts lessons 4-5 at 2.5-4.5 hours a month, so measure real usage before going longer.

## 2. Course review (2026-12-20; evidence in docs/teaching_research.md, section 9)
- **New items per lesson (after unit 2, at the lesson 12 review):** unit 2 keeps 10-12. Decide then whether to go to 8-10, from how the review load and accuracy hold up. (Settled 2026-12-26: every phrase keeps its typing and reading cards; the review cap is 45 due cards, up from 30.)
