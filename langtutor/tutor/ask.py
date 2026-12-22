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
learning {language}, by ear first, then reading and texting. They just pressed "Ask" during a lesson.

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


def ask(llm: LLM, *, question: str, context: dict[str, Any], language: str, instruction: str,
        dialect: str, session_id: int | None = None) -> Answer:
    question = question.strip()[:MAX_QUESTION]
    system = SYSTEM.format(language=language, instruction=instruction, dialect=dialect)
    user = _render(context) + f"\n\nThe learner's question:\n{question}"
    return llm.parse("ask", system, user, Answer, session_id=session_id,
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
        lines.append(f"Their last answer: they said or typed “{fb.get('heard', '')}”, expected “{fb.get('expected', '')}”"
                     f" (marked {fb.get('verdict', '')}).")
    if ctx.get("missed"):
        lines.append("Missed so far today: " + ", ".join(ctx["missed"]))
    if ctx.get("known"):
        lines.append("Phrases the learner has met so far:\n" + "\n".join(f"- {k}" for k in ctx["known"]))
    return "\n".join(lines)
