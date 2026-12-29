# Language Tutor: goal and working agreement

Read this first each session. Keep it short and update "Where we are" when it changes.
This repo is public: no personal details here.

## Goal

Teach the learner to **understand, speak, read and write** everyday Spanish, starting
from zero: Venezuelan first, then Mexican and other Latin American Spanish.

**End goal:** conversational Spanish: holding real conversations with a Venezuelan family, at
their speed. That takes well over 90 days, so the course runs in **90-day stages**, each
ending in a test: stage 1 (now) takes a complete beginner to A1.

- **Order of priority:** listening and speaking lead; reading and writing follow with the
  same phrases, mostly as texting.
- **Format:** a lesson a day, with spaced review: 30-45 minutes for now (the
  learner's choice, 2026-12-25); up to an hour is fine when the review load needs it (2026-12-26). Extra time
  goes to review, speaking and texting, not more new items.
- **Languages are swappable:** anything language-specific belongs in a language profile
  or a course, not in the engine. Don't build a second language until the Spanish
  course works end to end.
- **Limits:** self-hosted, one learner, $5-10 a month in total.

**The test for any new work:** does it help the learner take tomorrow's lesson, or learn
more from it? If not, it goes under "Parked" in docs/roadmap.md.

## How to work with the user

- **Push back.** If an idea looks wrong or there's a better way, say so plainly, with the
  reason. Don't agree just to be agreeable.
- **Research first, then the learner's data.** On teaching questions, go with what the
  research suggests (say how strong the evidence is; notes: docs/teaching_research.md).
  At each review lesson, look at how the learner actually did and adjust from that.
- **Side tracks are fine, but name them.** Say when a request is one, finish or park it,
  then say what the next step on the main path is.
- One topic at a time; discuss design before building.

## Where we are (2026-12-26)

**Works:** browser lessons (phone and tablet too, over Tailscale): listen, say, "what
does it mean?" by ear, recall in groups of four, then a mixed review (at most 45 older
cards, including typing and reading cards; "Oops, wrong button" undoes a slip); sound-by-sound pronunciation tips; syllable help (a weak word shown by syllable, then built up from the weak syllable, also as "Hard words" in Practice more); an "Ask" button
for questions to the tutor (Claude Haiku); an end-of-lesson spoken conversation with the tutor (from lesson 3) and its takeaways; "Why?" after a miss; a progress note after each lesson (and a unit report after review lessons) that adjusts the next lesson; natural-speed lines; the dialogue (listen, then say your lines); review lessons (recall round
weakest first, quick listening, situations, roles swapped, can-do check); "make your own"
(swap a word in a known frame, from unit 2); "Practice more", an extra 10-minute round on demand; texting (a WhatsApp-style chat with the lesson's character, from lesson 8); lesson 0, "Sounds and letters" (how letters sound, letter names, spelling; any time, no review cards);
lessons grouped by unit on the home page; a Slower button; "also right" for same-meaning answers; sound tip at the start, culture note at the end; pronunciation scores; review schedule;
resuming. Units 1-2 (lessons 1-12) are written; units 3-15 are outlined.

**Lessons taken:** 1-7 (2026-12-20 to 12-27; lessons 3-5 ran 26-37 min). Accuracy holds
steady through a lesson; speaking from memory 81-91% right, by ear 95-100%. Lesson 7: Whisper
misheard short answers (es de, americano), now rescued by the pronunciation score; tú/usted
is the real sticking point. Lesson 8 is next, the first with texting.

**Next, in order:**
1. After lesson 8: see how texting went (prompt, short forms, corrections).
2. Unit 3: draft around lesson 11 (Claude Code drafts, a separate Opus agent reviews),
   finish with the lesson 12 report before lesson 13.

**Planned features and parked ideas:** docs/roadmap.md.

## Where things are

- docs/architecture.md: system design and running costs
- docs/engine_design.md: lesson flow, answer checking, scheduling
- courses/es-VE/course.yaml: the 90-day outline
- docs/roadmap.md: planned features (with design notes) and parked ideas
- OPEN_QUESTIONS.md: undecided questions only
