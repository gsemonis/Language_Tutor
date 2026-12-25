"""The "Ask" button: the learner asks a question during a lesson and gets a short answer.

The answer is in the instruction language (English), with up to three Spanish examples
that the app reads aloud. The tutor sees the lesson, the current step and the phrases
the learner has met, so it can answer about what's on screen and keep its examples
within reach. The learner's name never leaves the machine: it is sent as {name}.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from langtutor.tutor.llm import LLM

MAX_QUESTION = 500  # characters


class Example(BaseModel):
    es: str = Field(description="A short example in the target language, as it would be said")
    en: str = Field(description="Its meaning in the instruction language")


class Answer(BaseModel):
    answer: str = Field(description="The answer: at most 4 short sentences, plain words, no markdown")
    examples: list[Example] = Field(description="0 to 3 examples that help, simplest first")


SYSTEM = """You are a friendly tutor inside a language-learning app. The learner is an adult beginner \
learning {language}, by ear first, then reading and texting. They just pressed "Ask", during a lesson or between lessons.

How to answer:
- Answer in {instruction} in at most 4 short sentences, in plain words. No grammar jargon unless \
you explain it. No markdown.
- Answer the question that was asked. If it's about what's on screen, use the lesson context.
- Examples: 0 to 3, short, using phrases the learner already knows where you can. Give the \
example as it is said, with normal spelling and accents.
- If you are not sure about a regional usage, say so rather than guess.
- If the question has nothing to do with the language, answer in one sentence and point back to the lesson.
- The learner's name appears as {{name}}; keep it that way.

About this course: {dialect}"""

WHY_QUESTION = "Why was my answer wrong, and how do I remember the right one?"
WHY_RULES = """

This is a "Why?" tap right after a miss. Answer in 2 or 3 sentences, talking to the learner as "you":
- Say what the difference was between their answer and the right one, then give one way to remember it.
- If they gave no answer, skip the comparison (don't guess what they might have said): explain \
the right one and help them remember it.
- If what speech recognition heard sounds like the right answer (e.g. "Ceveret" for "chévere", \
"Pedro" for "pero"), say it probably misheard them, and point to the sound that may have caused it \
(see their weak sounds, if listed). Don't explain a mistake they didn't make.
- For a wrong pick in a listening or reading check, say what the phrase means, what the one they \
picked means (if it's a phrase they know), and how to tell them apart.
- One example: the right answer, or a short phrase using it."""


def ask(llm: LLM, *, question: str, context: dict[str, Any], language: str, instruction: str,
        dialect: str, session_id: int | None = None, why: bool = False) -> Answer:
    """A typed question, or with why=True the one-tap "Why?" after a miss."""
    question = WHY_QUESTION if why else question.strip()[:MAX_QUESTION]
    system = SYSTEM.format(language=language, instruction=instruction, dialect=dialect)
    if why:
        system += WHY_RULES
    user = _render(context) + f"\n\nThe learner's question:\n{question}"
    return llm.parse("why" if why else "ask", system, user, Answer, session_id=session_id,
                     request={"question": question, "context": context})


def _render(ctx: dict[str, Any]) -> str:
    lines = [f"Lesson {ctx.get('lesson_id')}: {ctx.get('lesson_title')}"]
    if ctx.get("goals"):
        lines.append("Goals: " + "; ".join(ctx["goals"]))
    step = ctx.get("step") or {}
    if step:
        lines.append(f"On screen now ({step.get('what', '')}): {step.get('es', '')} = {step.get('en', '')}"
                     + (f" ({step['notes']})" if step.get("notes") else ""))
    fb = ctx.get("feedback")
    if fb:
        if fb.get("heard"):
            lines.append(f"Their last answer: they said or typed “{fb['heard']}”, expected “{fb.get('expected', '')}”"
                         f" (marked {fb.get('verdict', '')}).")
        elif fb.get("note"):  # a pick in a listening or reading check: the note says what they picked
            lines.append(f"Their last answer was wrong; the right answer: “{fb.get('expected', '')}”.")
        else:
            lines.append(f"No answer given (the learner pressed “Show me” or “I don't know”). "
                         f"The right answer: “{fb.get('expected', '')}”.")
        if fb.get("note"):
            lines.append(f"The app told them: {fb['note']}")
        if fb.get("weak"):
            lines.append("Their weakest sounds in that answer: " + "; ".join(fb["weak"]))
    if ctx.get("missed"):
        lines.append("Missed so far today: " + ", ".join(ctx["missed"]))
    if ctx.get("known"):
        lines.append("Phrases the learner has met so far:\n" + "\n".join(f"- {k}" for k in ctx["known"]))
    return "\n".join(lines)
