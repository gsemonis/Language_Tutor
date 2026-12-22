# Language Tutor: goal and working agreement

Read this first each session. Keep it short and update "Where we are" when it changes.
This repo is public: no personal details here.

## Goal

Teach the learner to **understand, speak, read and write** everyday Spanish, starting
from zero: Venezuelan first, then Mexican and other Latin American Spanish.

- **Order of priority:** listening and speaking lead; reading and writing follow with the
  same phrases, mostly as texting.
- **Format:** a 30-minute lesson a day for 90 days, with spaced review.
- **Languages are swappable:** anything language-specific belongs in a language profile
  or a course, not in the engine. Don't build a second language until the Spanish
  course works end to end.
- **Limits:** self-hosted, one learner, $5-10 a month in total.

**The test for any new work:** does it help the learner take tomorrow's lesson, or learn
more from it? If not, it goes under "Parked".

## How to work with the user

- **Push back.** If an idea looks wrong or there's a better way, say so plainly, with the
  reason. Don't agree just to be agreeable.
- **Research first, then the learner's data.** On teaching questions, go with what the
  research suggests (say how strong the evidence is; notes: docs/teaching_research.md).
  At each review lesson, look at how the learner actually did and adjust from that.
- **Side tracks are fine, but name them.** Say when a request is one, finish or park it,
  then say what the next step on the main path is.
- One topic at a time; discuss design before building.

## Where we are (2026-12-20)

**Works:** browser lessons (phone and tablet too, over Tailscale): listen, say, "what
does it mean?" by ear, recall in groups of four, then a mixed review (at most 30 older
cards, including typing and reading cards; "Oops, wrong button" undoes a slip); sound-by-sound pronunciation tips; an "Ask" button
for questions to the tutor (Claude Haiku); an end-of-lesson spoken conversation with the tutor (from lesson 3) and its takeaways; natural-speed lines; the dialogue (listen, then say your lines); "also right" for same-meaning answers; sound tip at the start, culture note at the end; pronunciation scores; review schedule;
resuming. Lessons 1-6 are written; units 2-15 are outlined.

**Lessons taken:** 1 (2026-12-20, 13 min), 2 (2026-12-21, 19 min). Under 30 minutes
because typing, texting and the tutor aren't all in yet.

**Next, in order:**
1. The LLM tutor (Ask and the end-of-lesson conversation are done): "Why?" after a miss.
2. Progress notes: after each lesson, code counts the results (times, misses, weak sounds,
   trends) and the tutor writes a short note that guides the next lesson; a fuller report
   after each review lesson.
3. Write unit 2 before the learner reaches lesson 7.
4. The texting exercise (a short WhatsApp-style chat per lesson).

**Parked:** an English course for Spanish speakers; a native phone app; starting the tutor
automatically at login; a "practice more" round; a lesson timer.

## Where things are

- docs/architecture.md: system design and running costs
- docs/engine_design.md: lesson flow, answer checking, scheduling
- courses/es-VE/course.yaml: the 90-day outline
- OPEN_QUESTIONS.md: undecided questions only
