"""Progress notes: after each lesson, a short note to the learner written from the numbers
(langtutor/engine/progress.py), with a few safe changes for the next lesson; after each
review lesson, a fuller report across the unit for the learner and the course author.

What the note may change is deliberately narrow (decided 2026-12-21, to be re-reviewed
after lesson 7): which items come back early in the next review, one short sound
drill, and (from 2026-12-31) which verb patterns get extra who-is-it and
change-the-person cards. Anything bigger (pace, items per lesson, lesson length) goes in the review report
as a suggestion, to be decided at the review. The code checks every change against the
allowed values; anything else is dropped.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from langtutor.tutor.llm import LLM

MAX_REVIEW_FIRST = 6
MAX_FORM_PRACTICE = 2


class Adjustments(BaseModel):
    review_first: list[str] = Field(description="Item ids from the candidate list to bring back early in the "
                                                "next lesson, most important first; empty if none needed")
    sound_drill: str | None = Field(description="One sound from the sound list for a short drill at the start "
                                                "of the next lesson, or null if no sound needs it")
    form_practice: list[str] = Field(default_factory=list,
                                     description="Pattern ids from the verb-pattern candidate list to practise "
                                                 "again next lesson; empty if none needed")


class LessonNote(BaseModel):
    note: str = Field(description="3 to 5 short sentences to the learner (\"you\"): what went well, with a "
                                  "number, and what to watch")
    for_tomorrow: str = Field(description="One sentence: the one thing to focus on next lesson")
    adjust: Adjustments


class Suggestion(BaseModel):
    change: str = Field(description="A concrete change for the next unit")
    why: str = Field(description="The numbers behind it, in one sentence")


class ReviewReport(BaseModel):
    summary: str = Field(description="One paragraph on how the unit went, with numbers")
    sticking: list[str] = Field(description="What is sticking well (short phrases)")
    struggling: list[str] = Field(description="What is not sticking yet (short phrases)")
    suggestions: list[Suggestion] = Field(description="1 to 4 changes for the next unit: pace, new items per "
                                                      "lesson, lesson length, what to practise more")


NOTE_SYSTEM = """You are the tutor in a language app, writing a short note to an adult beginner learning \
{language} after today's lesson. You get the lesson's numbers, counted by the app; don't invent \
others. Write in {instruction}, plain and warm, no markdown, no exclamation-mark gushing.

- note: 3 or 4 short sentences, at most 3 numbers in all. Start with one thing that went well, \
with its number. Then what to watch (a phrase they keep missing, a sound, or a trend compared with \
earlier lessons, judged by the percentages). Don't list every miss.
- Don't explain how to pronounce anything (stress, mouth position): the app has checked tips for \
that. Just name the sound or the word.
- Keys missing or null mean that part wasn't in the lesson; don't mention it.
- "minutes" is time worked; "minutes_paused" is interruptions, not lesson length: don't call a \
lesson long because of them.
- Speech recognition sometimes mishears: an answer that sounds like the right one (e.g. "Ceveret" for \
"chévere") points to pronunciation, not memory.
- for_tomorrow: one sentence, the one thing to focus on next lesson.
- adjust.review_first: ids from the candidate list worth bringing back early next lesson (missed \
today, or missed in several lessons), most important first, at most {max_review}. Empty if nothing \
needs it.
- "verb_forms" counts first tries at verb forms by person (me llamo / te llamas / se llama...). \
A "mixup" is the right verb in the wrong person's form: a problem choosing the form for who it's \
about, not remembering the phrase, so name the pattern (e.g. "usted takes the he / she form"), \
not the card. "other_misses" were missed some other way.
- adjust.form_practice: pattern ids from the verb-pattern candidate list to practise again next \
lesson (mix-ups today, or under 80% right), at most {max_forms}. Empty if none needs it.
- adjust.sound_drill: one sound from the sound list if a sound was clearly weak (well below the \
teacher, or a word missed because of it); otherwise null. Use only the sound's name as listed.

About this course: {dialect}"""

REPORT_SYSTEM = """You are the tutor in a language app. The learner, an adult beginner learning {language}, \
just finished a review lesson at the end of a unit. Write a report for the learner and the course \
author from the app's numbers for each lesson in the unit (don't invent others), in {instruction}, \
no markdown.

The course aims for daily lessons of 30-45 minutes over 90 days, up to an hour when the review \
load needs it (the learner's choice), listening and speaking first. "minutes" is time worked; \
"minutes_paused" is interruptions (gaps of over 4 minutes), not part of the lesson's length; lessons shorter than 30 minutes are a gap to fill, not a length \
to keep, and extra time goes to review and speaking, not more new items. Teaching \
choices follow research by default and are tuned from the learner's data at each review, so make \
suggestions concrete and tied to the numbers (e.g. "lessons ran 13-19 minutes: add more review \
or a longer conversation", "by-ear checks were 95%+: use faster or more varied voices"). \
Speech recognition sometimes mishears; a miss that sounds like the right answer points to \
pronunciation, not memory. A null or missing value means that part wasn't in the lesson by design \
(e.g. the conversation with the tutor starts at lesson 3); don't suggest adding it. Don't give \
pronunciation instructions (stress, mouth position); name the sound or word instead. \
"verb_forms" counts first tries at verb forms by person; a "mixup" is the right verb in \
the wrong person's form (choosing the form, not memory of the phrase): report it by pattern and \
person (e.g. "tú vs usted forms: 6 of 10"), not as trouble with single cards. \
The review lesson includes the learner's own can-do self-check (yes / mostly / not yet): \
compare it with the numbers, and point out where they disagree (feeling unsure about something \
the numbers say is solid, or the reverse).

About this course: {dialect}"""


class NoteWriter:
    def __init__(self, llm: LLM, *, language: str, instruction: str, dialect: str, sounds: list[str]) -> None:
        self.llm = llm
        self.language = language
        self.instruction = instruction
        self.dialect = dialect
        self.sounds = sounds

    def note(self, stats: dict[str, Any], candidates: dict[str, str],
             form_candidates: dict[str, str] | None = None) -> LessonNote:
        system = NOTE_SYSTEM.format(language=self.language, instruction=self.instruction, dialect=self.dialect,
                                    max_review=MAX_REVIEW_FIRST, max_forms=MAX_FORM_PRACTICE)
        user = ("Today's numbers (JSON):\n" + json.dumps(stats, ensure_ascii=False, indent=1)
                + "\n\nCandidates for review_first (id: phrase):\n"
                + ("\n".join(f"- {k}: {v}" for k, v in candidates.items()) or "(none)")
                + "\n\nCandidates for form_practice (id: verb pattern):\n"
                + ("\n".join(f"- {k}: {v}" for k, v in (form_candidates or {}).items()) or "(none)")
                + "\n\nSound list: " + ", ".join(self.sounds))
        note = self.llm.parse("note", system, user, LessonNote, session_id=stats["session_id"],
                              request={"stats": stats, "candidates": candidates})
        # Keep only allowed changes.
        note.adjust.review_first = [i for i in dict.fromkeys(note.adjust.review_first)
                                    if i in candidates][:MAX_REVIEW_FIRST]
        note.adjust.form_practice = [p for p in dict.fromkeys(note.adjust.form_practice)
                                     if p in (form_candidates or {})][:MAX_FORM_PRACTICE]
        if note.adjust.sound_drill not in self.sounds:
            note.adjust.sound_drill = None
        return note

    def report(self, unit: list[dict[str, Any]]) -> ReviewReport:
        system = REPORT_SYSTEM.format(language=self.language, instruction=self.instruction, dialect=self.dialect)
        user = "Each lesson in the unit, in order (JSON):\n" + json.dumps(unit, ensure_ascii=False, indent=1)
        return self.llm.parse("report", system, user, ReviewReport, session_id=unit[-1]["session_id"],
                              request={"unit": [u["session_id"] for u in unit]}, max_tokens=6000)
