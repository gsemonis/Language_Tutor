"""The texting exercise: a short WhatsApp-style chat at the end of a lesson (from lesson
8). The lesson's character texts the learner later the same day; the learner types.

The character texts the way people do (short forms such as q, xq, tb; accents often left
out), using only phrases the learner has met. Short forms come in gradually: the code
picks which ones the character may use and which one or two are new today (shown with
their full form the first time). The learner writes normally; short forms and missing
accents are fine. A real mistake gets a "Better:" line with the full version, and the
chat carries on (a recast; docs/teaching_research.md, section 3). Each call is stateless:
the whole chat so far is sent every turn. The learner's name is sent as {name}.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import BaseModel, Field

from langtutor.tutor.chat import _learner
from langtutor.tutor.llm import LLM

MAX_TURNS = 6  # learner replies, unless the session passes its own limits (shorter early on)
MIN_TURNS = 4  # the character may close the chat from here
NEW_FORMS = 2  # short forms introduced per chat


class TextReply(BaseModel):
    text: str = Field(description="Your message, texting style: short, may use the allowed short forms, "
                                  "accents often left out")
    full: str = Field(description="The same message in full standard spelling, with accents and ¿ ¡, "
                                  "short forms written out")
    en: str = Field(description="Its meaning in the instruction language")
    better: str | None = Field(description="If the learner's last message had a real mistake: the same "
                                           "message corrected, in full standard spelling. Else null")
    why: str | None = Field(description="If better is set: one short sentence on why, in the instruction "
                                        "language. Else null")
    hint_en: str = Field(description="An idea for the learner's next message, in the instruction language")
    hint_es: str = Field(description="A simple way to write that, in full standard spelling, using phrases they know")
    goal_done: bool = Field(description="True only if every part of the learner's goal has happened in the "
                                        "chat, counting this message")
    finished: bool = Field(description="True if your message closes the chat")


class TextOpening(TextReply):
    task_en: str = Field(description="The learner's goal for this chat, one short sentence, in the "
                                     "instruction language, starting with a verb")


SYSTEM = """You play {character} in a short text chat (like WhatsApp) inside a language app. The \
learner is an adult beginner learning {language}. They type their messages.

The situation: {setting} Later the same day, you text the learner.
You are {character}{gender}{role}. The learner plays themselves; their name appears as {{name}} \
(keep it that way). {learner}
Only you and the learner are in this chat. Don't write for or about anyone else: no questions about other people (él, ella, your family, friends), even if the phrases would allow it.

How to text:
- Write only {language}, in character, the way a friendly person texts: one or two short \
messages' worth, about 12 words at most. An emoji now and then is fine.
- The learner knows only the phrases in the list below. Build every message from those phrases \
and the words inside them, plus names, sí, no, y and mi. Nothing else, even easy words. If an \
idea needs other words, pick a different idea.
- {forms}
- In `text`, leave out accents and the opening ¿ ¡ about half the time, as people do. `full` is \
the same message written properly.
- End most messages with an easy question, so the learner knows what to write next.
- Vary your reactions: don't start every message the same way (not "chevere!" each time; at most once or twice in the whole chat). Laughter (jaja) at most twice in the whole chat.
- Never leave a placeholder like "..." or "X": make up the detail (a whole phone number, a \
city, a name) and write it out.
- Your first message opens the chat: greet them and start the topic. Don't answer a question \
nobody has asked yet.
- Every message moves the chat forward; never ask again something already asked or answered, \
and don't repeat what you've already said about yourself. Ask how they are only once, in any form.
- Keep one register all chat. If you call the learner usted, stay polite: no slang such as \
pana, chamo, epa or épale. If you use tú, stay with tú.
- Steer toward: {goals}.
- Use each known phrase only with the meaning the list gives it. "¿Cuántos son?" asks how \
many people there are, not how many digits; if a phrase doesn't fit what you mean, say \
something else.

The learner's messages:
- Don't correct inside your message, and don't explain grammar.
- Short forms, missing accents, missing ¿ ¡ and lowercase are NOT mistakes in a text chat. Nor \
are short answers ("bien", "sí, de Ohio"): people text that way.
- A real mistake (wrong word, wrong form such as tú/usted or soy/es, a missing word that \
makes it wrong, or a reply that ignores your question) goes in `better`. If you call the \
learner usted, they should use usted with you too: a tú form to you (eres, tienes, tú, te, \
¿y tú?) is a real mistake ("¿de dónde eres?" -> "¿De dónde es usted?"): their message corrected, in full standard spelling, \
changing as little as possible, with `why`. Otherwise `better` and `why` are null. They are \
only about the learner's last message.
- If you can't tell what they meant, ask the way a person would ("¿cómo así?", "no entendí").
- If they write in English, reply in character with a simple question that helps them say it \
in {language}.

Length: short. This learner knows few phrases yet, so the chat is {min_turns} to {max_turns} \
learner messages. Once the goal is done (every part of it: if it says to give a number and ask \
for yours, both have happened) and the learner has written {min_turns} messages, close it with \
a goodbye (finished=true) rather than asking more. Until then, steer toward the part still missing. If the learner says goodbye from \
message {min_turns} on, say goodbye back and close. On learner message {max_turns}, close it \
with a goodbye that fits.

Hints: hint_en is an idea for the learner's next message; hint_es is just that message in full \
standard spelling, using known phrases. On a closing message, the hint is how to say bye.

About this course: {dialect}"""


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


def forms_in(text: str, forms: list[dict[str, str]]) -> list[dict[str, str]]:
    """The short forms used in a message, in order of first appearance."""
    out, seen = [], set()
    for m in re.finditer(r"[^\W\d_]+", text):
        token = m.group(0).lower()
        for f in forms:
            if f["short"].lower() == token and token not in seen:
                out.append(f)
                seen.add(token)
    return out


def allowed_forms(forms: list[dict[str, str]], known_text: str) -> list[dict[str, str]]:
    """Short forms whose full words the learner has met ("q" only once "que" is known);
    forms with no full words (jaja) always."""
    words = set(re.findall(r"[^\W\d_]+", _plain(known_text)))
    return [f for f in forms if all(w in words for w in re.findall(r"[^\W\d_]+", _plain(f.get("full", ""))))]


class TextPartner:
    """Talks to the LLM for the text chat. Raises TutorUnavailable when it can't."""

    def __init__(self, llm: LLM, *, language: str, instruction: str, dialect: str,
                 forms: list[dict[str, str]] | None = None, voice_from: int = 10**6) -> None:
        self.llm = llm
        self.language = language
        self.instruction = instruction
        self.dialect = dialect
        self.forms = list(forms or [])
        self.voice_from = voice_from  # lessons from here get one voice note per chat

    def _system(self, ctx: dict[str, Any]) -> str:
        gender = {"female": " (a woman)", "male": " (a man)"}.get(ctx.get("gender") or "", "")
        old, new = ctx.get("forms_known") or [], ctx.get("forms_new") or []
        if old or new:
            parts = []
            if old:
                parts.append("Short forms you may use freely: " + ", ".join(f"{f['short']} ({f['full'] or 'laughter'})" for f in old) + ".")
            if new:
                parts.append("New today: " + ", ".join(f"{f['short']} ({f['full'] or 'laughter'})" for f in new)
                             + ". Use each where it fits naturally, early in the chat if you can; leave one "
                             "out rather than force it into a message where it makes no sense.")
            forms = " ".join(parts) + " No other short forms or abbreviations."
        else:
            forms = "Don't use short forms or abbreviations yet."
        return SYSTEM.format(character=ctx["character"], gender=gender, language=self.language,
                             setting=ctx["setting"], role=f", {ctx['role']}" if ctx.get("role") else "",
                             learner=_learner(ctx), forms=forms,
                             goals="; ".join(ctx.get("goals") or []) or "a friendly chat",
                             min_turns=_limits(ctx)[0], max_turns=_limits(ctx)[1], dialect=self.dialect)

    def open(self, ctx: dict[str, Any], session_id: int | None = None) -> TextOpening:
        user = _render(ctx, []) + "\n\nSend your first message, and write the learner's goal."
        return self.llm.parse("text", self._system(ctx), user, TextOpening, session_id=session_id,
                              request={"context": ctx, "messages": []}, max_tokens=3000)

    def reply(self, ctx: dict[str, Any], messages: list[dict[str, Any]], session_id: int | None = None) -> TextReply:
        n = sum(1 for m in messages if m["you"])
        fewest, most = _limits(ctx)
        note = f"\n\nThat was learner message {n} of at most {most}."
        if n >= most:
            note += " Close the chat now."
        elif n >= fewest:
            note += " If the goal is done, close the chat now with a goodbye."
        user = _render(ctx, messages) + note + "\n\nYour next message:"
        r = self.llm.parse("text", self._system(ctx), user, TextReply, session_id=session_id,
                           request={"context": ctx, "messages": messages}, max_tokens=3000)
        if r.finished and not r.goal_done and n < most:
            # Lesson 10 closed after two replies with half the goal undone: ask once more.
            user = (_render(ctx, messages) + f"\n\nThat was learner message {n} of at most {most}. "
                    "The goal isn't done yet, so don't close: write a message that moves toward the "
                    "part still missing.\n\nYour next message:")
            r = self.llm.parse("text", self._system(ctx), user, TextReply, session_id=session_id,
                               request={"context": ctx, "messages": messages, "retry": "goal not done"},
                               max_tokens=3000)
        return r


def _limits(ctx: dict[str, Any]) -> tuple[int, int]:
    """(fewest, most) learner messages: from the session if it gives them."""
    return int(ctx.get("min_turns") or MIN_TURNS), int(ctx.get("max_turns") or MAX_TURNS)


def _render(ctx: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    lines = [f"Lesson {ctx.get('lesson_id')}: {ctx.get('lesson_title')}"]
    if ctx.get("task"):
        lines.append(f"The learner's goal for this chat: {ctx['task']}")
    if ctx.get("known"):
        lines.append("Phrases the learner has met (today's are last):\n" + "\n".join(f"- {k}" for k in ctx["known"]))
    if messages:
        lines.append("The chat so far:")
        for m in messages:
            lines.append(f"{'Learner' if m['you'] else ctx['character']}: {m['text']}")
    return "\n".join(lines)
