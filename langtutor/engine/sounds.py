"""Lesson 0, "Sounds and letters": how letters sound and what they're called.

Built from the course's sounds.yaml, outside the numbered lessons: its words aren't
course items, so they get no review cards and don't count as known phrases. Shown as
lesson 0; stored as SOUNDS_LESSON, since practice rounds already use lesson_id 0.

Part 1: for each sound, a "sound" step (the tip, the sound on its own, the words) and a
say step per word, scored as usual (single sounds are too short to score, so the words
are). Part 2: the letter names (a "sound" step with the alphabet), said back a few at a
time; words spelled out to type ("spell"); words to spell out loud (builds).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import islice, product
from langtutor.engine.course import Build, Course, Item, Lesson

SOUNDS_LESSON = -1
SHOWN_AS = 0  # the number the learner sees


@dataclass
class Section:
    title: str  # phase title: "Sound 3 of 17 · i"
    tip: str = ""
    shown: list[str] = field(default_factory=list)  # what a "sound" step lists
    spoken: list[str] = field(default_factory=list)  # what each listed entry plays
    members: list[str] = field(default_factory=list)  # (kind:key) of the steps in this section


@dataclass
class SoundsLesson:
    lesson: Lesson
    items: dict[str, Item]
    plan: list[tuple[str, str]]
    sections: dict[str, Section]  # by section key
    section_of: dict[str, str]  # "kind:key" -> section key

    def place(self, kind: str, key: str) -> tuple[str, int, int]:
        """(phase title, position, total) of a step within its section."""
        sec = self.sections[self.section_of[f"{kind}:{key}"]]
        return sec.title, sec.members.index(f"{kind}:{key}") + 1, len(sec.members)


# How speech recognition writes some letter names (checked on the teacher voices,
# 2026-12-28): "B. Larga", "B. corta", "C. U.", "doble v". Single-letter names come out as
# capitals ("E. F. G. H."), which the checker accepts as written; the rest is left to the
# pronunciation score, like any misheard answer.
HEARD_AS = {"b": ["b", "b larga"], "v": ["v", "b corta", "v corta"], "w": ["w", "doble v", "doble b"],
            "q": ["q", "c u"], "y": ["y", "i griega"]}
MAX_ACCEPT = 64


def heard_forms(letters: list[str]) -> tuple[str, ...]:
    """Ways speech recognition may write these letters said by name, as accepted answers."""
    options = [HEARD_AS.get(c, [c]) for c in letters]
    return tuple(" ".join(p) for p in islice(product(*options), MAX_ACCEPT))


def names(word: str, letters: dict[str, str]) -> list[str]:
    """The letter names that spell `word` ("hola" -> hache, o, ele, a)."""
    return [letters[c] for c in word.lower()]


def available(course: Course) -> bool:
    return bool(course.sounds.get("sounds"))


def sounds_lesson(course: Course) -> SoundsLesson:
    raw = course.sounds
    items: dict[str, Item] = {}
    plan: list[tuple[str, str]] = []
    sections: dict[str, Section] = {}
    section_of: dict[str, str] = {}

    def add(sec_key: str, kind: str, key: str) -> None:
        plan.append((kind, key))
        section_of[f"{kind}:{key}"] = sec_key
        sections[sec_key].members.append(f"{kind}:{key}")

    sounds = raw.get("sounds") or []
    for n, s in enumerate(sounds):
        sec = f"s{n}"
        words = s.get("words") or []
        sections[sec] = Section(title=f"Sound {n + 1} of {len(sounds)} · {s['letters']}", tip=s.get("tip", ""),
                                shown=[s.get("hear", "")] + [w["es"] for w in words],
                                spoken=[s.get("hear", "")] + [w["es"] for w in words])
        add(sec, "sound", sec)
        for k, w in enumerate(words):
            item = Item(id=f"sound-{n}-{k}", es=w["es"], en=w.get("en", ""), lesson_id=SOUNDS_LESSON,
                        notes=s.get("tip", ""))
            items[item.id] = item
            add(sec, "say", item.id)

    alphabet = [(x["letter"], x["name"]) for x in raw.get("letters") or []]
    letters = dict(alphabet)
    if alphabet:
        sections["names"] = Section(title="Letter names", tip=raw.get("letters_tip", ""),
                                    shown=[f"{c.upper()} · {name}" for c, name in alphabet],
                                    spoken=[name for _, name in alphabet])
        add("names", "sound", "names")
        size = int(raw.get("letter_group") or 4)
        for g in range(0, len(alphabet), size):
            group = alphabet[g:g + size]
            item = Item(id=f"letters-{g // size}", es=", ".join(name for _, name in group),
                        en="The letters " + ", ".join(c.upper() for c, _ in group),
                        lesson_id=SOUNDS_LESSON, accept=heard_forms([c for c, _ in group]),
                        notes=raw.get("letters_tip", "") if g == 0 else "")
            items[item.id] = item
            add("names", "say", item.id)

    by_ear = raw.get("spell_by_ear") or []
    aloud = raw.get("spell_aloud") or []
    builds: list[Build] = []
    if by_ear or aloud:
        sections["spell"] = Section(title="Spelling")
    for word in by_ear:
        item = Item(id=f"spell-{word}", es=word, en="Type the word you hear spelled out.", lesson_id=SOUNDS_LESSON,
                    say=", ".join(names(word, letters)))
        items[item.id] = item
        add("spell", "spell", item.id)
    for word in aloud:
        spelled = names(word, letters)
        builds.append(Build(en=word, es=", ".join(spelled),
                            accept=heard_forms(list(word))))
        add("spell", "build", str(len(builds) - 1))

    lesson = Lesson(id=SOUNDS_LESSON, unit=0, title=raw.get("title", "Sounds and letters"),
                    goals=list(raw.get("goals") or []), new_items=list(items.values()), connected_speech=[],
                    builds=builds)
    return SoundsLesson(lesson, items, plan, sections, section_of)

