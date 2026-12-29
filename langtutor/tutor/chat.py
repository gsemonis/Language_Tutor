"""The end-of-lesson conversation: a short spoken exchange with a character from the
lesson's setting, then two or three takeaways to say again.

The character speaks only phrases the learner has met (plus at most one new word), and
doesn't correct during the conversation: slips that don't block meaning are noted for
the wrap-up, and when it can't understand, it asks the way a person would ("¿Cómo?")
so the learner fixes it themselves (prompts beat recasts; docs/teaching_research.md,
section 3). Each call is stateless: the whole transcript so far is sent every turn.
The learner's name is sent as {name}.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from langtutor.tutor.llm import LLM

MAX_TURNS = 8  # learner turns
MIN_TURNS = 4  # the character may close the scene from here (the session may pass fewer)
WRAP_FROM = 6  # turn at which the character starts closing the scene


class Slip(BaseModel):
    said: str = Field(description="What the learner said, as transcribed")
    better: str = Field(description="A short, natural way to say it, using phrases they know")
    why: str = Field(description="One short sentence in the instruction language")


class Reply(BaseModel):
    understood: bool = Field(description="False only if you couldn't tell what the learner meant")
    reply_es: str = Field(description="Your line, in character: one or two short sentences")
    reply_en: str = Field(description="Its meaning in the instruction language")
    new_word: str | None = Field(description="If this line uses a word the learner hasn't met: 'word = meaning'")
    slip: Slip | None = Field(description="A mistake in the learner's last line worth a takeaway, else null")
    hint_en: str = Field(description="An idea for what the learner could say next, in the instruction language")
    hint_es: str = Field(description="A simple way to say that, using phrases they know")
    finished: bool = Field(description="True if your line closes the conversation")


class Opening(Reply):
    task_en: str = Field(description="The learner's goal for this conversation, one short sentence, "
                                     "in the instruction language, starting with a verb")


class Takeaway(BaseModel):
    said: str = Field(description="What the learner said")
    better: str = Field(description="The better version to practise saying")
    en: str = Field(description="Meaning of the better version")
    why: str = Field(description="One short sentence on why")


class WrapUp(BaseModel):
    well_done: str = Field(description="One specific thing the learner did well, one sentence")
    takeaways: list[Takeaway] = Field(description="0 to 3 takeaways, most useful first")


SYSTEM = """You play {character} in a short spoken practice conversation inside a language app. \
The learner is an adult beginner learning {language} by ear. They speak by voice; their words \
reach you through speech recognition, which makes mistakes.

The scene: {setting}
You are {character}{gender}{role}. The learner plays themselves; their name appears as {{name}} (keep it that way). \
{learner}
You and the learner are the only two people talking. Don't introduce, mention or speak to anyone \
else, and don't answer for anyone else, even if the scene mentions other people.

How to talk:
- Speak only {language}, in character. One or two short sentences, about 12 words at most.
- The learner knows only the phrases in the list below. Build every line from those phrases and \
the words inside them, plus names, sí, no, y and mi. Nothing else: no other verbs, questions or \
expressions, even easy ones (not "¿te gusta...?", "fue un gusto", "conocerte", "aquí"). If an idea \
needs other words, pick a different idea that fits the list.
- The one exception: in the whole conversation you may use one word they haven't met, if it fits \
the scene; put it in new_word ("word = meaning"). Don't use a second one.
- End most lines with an easy question or opening, so the learner knows what to say next.
- Vary your reactions; don't start every line the same way (e.g. not "¡Chévere!" each time).
- If the learner's line already answers your question, move on to the next thing.
- Every line moves the scene forward. Read the conversation so far: never ask again something \
already asked or answered. Ask how they are only once, in any form (¿cómo estás?, ¿qué más?, \
¿todo bien?, ¿y tú? all count), and their name only once. When the greetings are done, use the \
scene for what comes next (offering something, thanking, introducing yourself, saying goodbye).
- Steer toward the learner's goal: {goals}.{steps}

The learner's mistakes:
- Don't correct during the conversation and don't explain grammar.
- If you can tell what they meant, answer naturally. If their last line had a real mistake \
(wrong phrase, wrong form, missing word), record it in slip and carry on. slip is only about \
their last line: null if that line was fine, even if an earlier one wasn't.
- Speech recognition errors are not mistakes: if the transcript sounds like a sensible phrase \
(e.g. "Ceveret" for "chévere", "Pedro" for "pero"), assume they said the sensible one.
- Only if you really can't tell what they meant, set understood=false and ask the way a real \
person would ("¿Cómo?", "¿Perdón?", "¿Qué?"). Don't give them the answer.
- If they say they don't understand (no entiendo, ¿cómo?, or English), say your last line again, \
simpler.
- If they answer in English, reply in character with a simple question that helps them say it in \
{language}.

Length: aim for {wrap_from} to {max_turns} learner turns. If the learner says goodbye from learner \
turn {min_turns} on, say goodbye back and close it (finished=true). From learner turn {wrap_from}, bring the \
scene to a natural close (a goodbye that fits). On learner turn {max_turns}, close it. Set \
finished=true on the line that closes it.

Hints: hint_en is an idea for the learner's next line; hint_es is just that line in {language}, \
using known phrases (no instructions, no "or"). On a closing line, the hint is how to say goodbye.

About this course: {dialect}"""

WRAP_SYSTEM = """You are a friendly tutor in a language app. The learner, an adult beginner learning \
{language}, just finished a short spoken conversation. Their lines came through speech recognition, \
which makes mistakes: never pick a recognition error (a sound-alike of a sensible phrase) as a takeaway.

Write:
- well_done: one specific thing they did well, in {instruction}, one sentence.
- takeaways: up to 3 things to say better, most useful first. Each must fix something real: a \
mistake, an answer in English, or a reply that didn't fit what was asked. Never rewrite a line \
that was already fine just to offer another way to say it; fewer is better than padding (0 is \
fine). "better" is short, natural for the course's dialect, and uses phrases they know. "why" is \
one short sentence in {instruction}.

The learner's name appears as {{name}}; keep it that way. {learner}

About this course: {dialect}"""

LEARNER = {
    "male": "The learner is a man: use the forms that fit him (encantado, este es {{name}}, bienvenido).",
    "female": "The learner is a woman: use the forms that fit her (encantada, esta es {{name}}, bienvenida).",
}
LEARNER_UNKNOWN = ("You don't know the learner's gender: avoid words about them that depend on it "
                   "(este/esta es {{name}}, encantado/encantada).")


def _learner(ctx: dict[str, Any]) -> str:
    return LEARNER.get(ctx.get("learner_gender") or "", LEARNER_UNKNOWN).replace("{{name}}", "{name}")


class ChatPartner:
    """Talks to the LLM for the conversation. Raises TutorUnavailable when it can't."""

    def __init__(self, llm: LLM, *, language: str, instruction: str, dialect: str) -> None:
        self.llm = llm
        self.language = language
        self.instruction = instruction
        self.dialect = dialect

    def _system(self, ctx: dict[str, Any]) -> str:
        gender = {"female": " (a woman)", "male": " (a man)"}.get(ctx.get("gender") or "", "")
        return SYSTEM.format(character=ctx["character"], gender=gender, language=self.language,
                             setting=ctx["setting"], goals="; ".join(ctx.get("goals") or []) or "a friendly chat",
                             wrap_from=_limits(ctx)[0], max_turns=_limits(ctx)[1], dialect=self.dialect,
                             learner=_learner(ctx), min_turns=int(ctx.get("min_turns") or MIN_TURNS),
                             role=f", {ctx['role']}" if ctx.get("role") else "", steps=_steps(ctx))

    def open(self, ctx: dict[str, Any], session_id: int | None = None) -> Opening:
        user = _render(ctx, []) + "\n\nStart the conversation with your first line, and write the learner's goal."
        return self.llm.parse("chat", self._system(ctx), user, Opening, session_id=session_id,
                              request={"context": ctx, "turns": []}, max_tokens=3000)

    def reply(self, ctx: dict[str, Any], turns: list[dict[str, Any]], session_id: int | None = None) -> Reply:
        learner_turns = sum(1 for t in turns if t["you"])
        wrap_from, max_turns = _limits(ctx)
        note = f"\n\nThat was learner turn {learner_turns} of at most {max_turns}."
        if learner_turns >= max_turns:
            note += " Close the conversation now."
        elif learner_turns >= wrap_from:
            note += " Start bringing the scene to a close."
        user = _render(ctx, turns) + note + "\n\nYour next line:"
        # Thinking stays on (low effort): without it, replies came in ~1.4 s instead of ~2.9 s
        # but lost track of the conversation and strayed outside the known phrases.
        return self.llm.parse("chat", self._system(ctx), user, Reply, session_id=session_id,
                              request={"context": ctx, "turns": turns}, max_tokens=3000)

    def wrap_up(self, ctx: dict[str, Any], turns: list[dict[str, Any]], slips: list[dict[str, Any]],
                session_id: int | None = None) -> WrapUp:
        system = WRAP_SYSTEM.format(language=self.language, instruction=self.instruction, dialect=self.dialect,
                                    learner=_learner(ctx))
        user = _render(ctx, turns)
        if slips:
            user += "\n\nMistakes noted during the conversation:\n" + "\n".join(
                f"- said “{s['said']}”, better “{s['better']}” ({s['why']})" for s in slips)
        return self.llm.parse("chat_wrap", system, user, WrapUp, session_id=session_id,
                              request={"context": ctx, "turns": turns, "slips": slips}, max_tokens=3000)


def _steps(ctx: dict[str, Any]) -> str:
    """The scene's plan, if the lesson gives one: models follow steps better than prohibitions."""
    steps = ctx.get("steps") or []
    if not steps:
        return ""
    listed = "\n".join(f"  {i}. {s}" for i, s in enumerate(steps, 1))
    return ("\n- The scene goes through these steps, in order. Each of your lines does the next step "
            "(two if they're short); once a step is done, don't go back to it. After the last step, "
            "close the conversation.\n" + listed)


def _limits(ctx: dict[str, Any]) -> tuple[int, int]:
    """(turn to start closing the scene, last turn): longer in review lessons."""
    max_turns = int(ctx.get("max_turns") or MAX_TURNS)
    wrap_from = max_turns - (MAX_TURNS - WRAP_FROM)
    return max(wrap_from, int(ctx.get("min_turns") or 0)), max_turns


def _render(ctx: dict[str, Any], turns: list[dict[str, Any]]) -> str:
    lines = [f"Lesson {ctx.get('lesson_id')}: {ctx.get('lesson_title')}"]
    if ctx.get("known"):
        lines.append("Phrases the learner has met (today's are last):\n" + "\n".join(f"- {k}" for k in ctx["known"]))
    if turns:
        lines.append("The conversation so far:")
        for t in turns:
            who = "Learner" if t["you"] else ctx["character"]
            lines.append(f"{who}: {t['es']}")
    return "\n".join(lines)
