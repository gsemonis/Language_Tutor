"""Review lessons' situations: does what the learner said fit the scene?

The lesson lists good answers and the app checks those first, for free. Only when the
answer matches none of them does the tutor judge whether it still fits (a greeting that
isn't on the list, say). The learner's name is sent as {name}.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from langtutor.tutor.llm import LLM


class Fit(BaseModel):
    fits: bool = Field(description="True if a native speaker would find it a natural thing to say here")
    note: str = Field(description="One short sentence for the learner, in the instruction language: why it "
                                  "works, or what doesn't fit (formal vs casual, time of day, wrong phrase)")


SYSTEM = """You check one answer in a language-learning app. The learner is an adult beginner learning \
{language} ({dialect}). They read a short scene in {instruction} and said something in {language} that \
fits it. Speech recognition wrote down what they said, so ignore spelling, punctuation and missing \
accents, and treat a near-miss spelling of the right words as what they meant.

Say it fits if a native speaker would find it a natural thing to say in that scene, even if it isn't \
one of the example answers. It doesn't fit if it's the wrong situation (a goodbye for a greeting, \
"buenos días" at night), the wrong level of politeness where that matters (casual slang to an older \
stranger), or not a real phrase. Small grammar slips that don't change the meaning still fit; mention \
them in the note. Write the note in {instruction}, talking to the learner as "you"."""


def situation_fits(llm: LLM, *, language: str, dialect: str, instruction: str, scene: str,
                   examples: list[str], said: str, session_id: int | None = None) -> Fit:
    user = (f"Scene: {scene}\nExample good answers: {' | '.join(examples)}\n"
            f"The learner said: “{said}”")
    return llm.parse("situation", SYSTEM.format(language=language, dialect=dialect, instruction=instruction),
                     user, Fit, session_id=session_id, request={"scene": scene, "said": said},
                     max_tokens=1500, think=False)
