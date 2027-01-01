"""Course content: load course.yaml and lesson files into typed objects, and validate them.

Content is read-only here; learner progress lives in the store (store.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ID_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@dataclass(frozen=True)
class Item:
    id: str
    es: str
    en: str
    lesson_id: int
    notes: str = ""
    tier: str = "core"  # core | culture
    accept: tuple[str, ...] = ()  # other correct answers
    say: str = ""  # optional respelled text for audio (e.g. Venezuelan "ehtoy"); display uses `es`
    same_as: tuple[str, ...] = ()  # ids of items with nearly the same meaning (also-right answers)
    # Optional whole phrase ("Ella es de Venezuela.") said in place of a fragment ("es de...")
    # when the learner says the item: speech recognition mishears a lone fragment, even the
    # teacher's own clip, and phrases are learned better in context. yaml: whole: {en:, es:}
    whole_en: str = ""
    whole_es: str = ""


@dataclass(frozen=True)
class ConnectedSpeech:
    es: str
    task: str  # count_words | repeat | spot
    target: str = ""
    notes: str = ""


@dataclass(frozen=True)
class Situation:
    """Review lessons: a scene described in English; the learner says something that fits."""
    en: str
    es: str  # a good answer, shown afterwards
    accept: tuple[str, ...] = ()  # other good answers (checked like `es`)
    notes: str = ""


@dataclass(frozen=True)
class Build:
    """Swap a word (from unit 2): an English prompt; the learner says a known frame with
    one slot changed. Checked by code only."""
    en: str  # the prompt: "Say you're from Mexico."
    es: str  # the answer, shown and played afterwards
    frame: str = ""  # shown as a hint: "soy de ___"
    accept: tuple[str, ...] = ()  # other right answers; "..." matches anything ("soy de ...")
    notes: str = ""


@dataclass(frozen=True)
class DialogueLine:
    speaker: str
    es: str
    en: str


@dataclass(frozen=True)
class Person:
    """Who a verb form is for (course.yaml `persons`): "tu" -> "you, a friend" (tú)."""
    id: str
    en: str
    es: str


@dataclass(frozen=True)
class Pattern:
    """A verb's forms by person, shown as a "who?" table (yaml: patterns). `forms` maps
    person id -> form, in the course's person order; `items` are the lesson items whose
    cards test a form, so a mix-up on them is logged as a form mistake."""
    id: str
    title: str  # "is called (names)"
    lesson_id: int
    forms: tuple[tuple[str, str], ...]
    items: tuple[str, ...] = ()
    notes: str = ""
    exact: bool = False  # match forms with their accents (possessive tu vs the pronoun tú)

    def form(self, person: str) -> str:
        return dict(self.forms).get(person, "")


@dataclass(frozen=True)
class WhoCard:
    """Who is it? (yaml: who_is_it): hear a sentence, pick who it's about. Only the verb
    form tells, so the learner has to notice it (processing instruction)."""
    es: str
    en: str
    pattern: str
    who: str  # person id
    notes: str = ""


@dataclass(frozen=True)
class PersonCard:
    """Change the person (yaml: change_person): an English prompt for a person other than
    in a known sentence; the learner says it with the right form. Checked by code only."""
    en: str  # "Ask her mother where she lives."
    es: str  # "¿Dónde vive usted?"
    pattern: str
    who: str
    start: str = ""  # the known sentence, shown: "¿dónde vives? (to a friend)"
    accept: tuple[str, ...] = ()
    notes: str = ""


@dataclass
class Lesson:
    id: int
    unit: int
    title: str
    goals: list[str]
    new_items: list[Item]
    connected_speech: list[ConnectedSpeech]
    dialogue_setting: str = ""
    learner_role: str = ""
    speakers: dict[str, str] = field(default_factory=dict)  # speaker -> "male" | "female" (voice choice)
    dialogue: list[DialogueLine] = field(default_factory=list)
    review: bool = False
    review_lessons: list[int] = field(default_factory=list)
    situations: list[Situation] = field(default_factory=list)  # review lessons
    builds: list[Build] = field(default_factory=list)  # swap a word (yaml: swap_a_word)
    patterns: list[Pattern] = field(default_factory=list)  # "who?" tables introduced here
    who_cards: list[WhoCard] = field(default_factory=list)  # yaml: who_is_it
    person_cards: list[PersonCard] = field(default_factory=list)  # yaml: change_person
    can_do: list[str] = field(default_factory=list)  # review lessons: the learner rates each
    pronunciation_focus: str = ""  # the lesson's sound tip, shown at the start
    sound_examples: list[str] = field(default_factory=list)  # words to hear with the tip
    culture_note: str = ""  # shown at the end
    conversation: dict[str, Any] = field(default_factory=dict)  # who the tutor plays (name, gender, role, speaker) and the scene's steps
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class Course:
    path: Path
    title: str
    raw: dict[str, Any] = field(repr=False)
    lessons: dict[int, Lesson] = field(default_factory=dict)
    sounds: dict[str, Any] = field(default_factory=dict, repr=False)  # sounds.yaml: lesson 0 (engine/sounds.py)
    language_profile: str = ""  # e.g. "es-VE": languages/<code>.yaml, and which answer checker to use
    persons: list[Person] = field(default_factory=list)  # course.yaml: who verb forms are for, in table order

    @property
    def items(self) -> dict[str, Item]:
        return {it.id: it for lesson in self.lessons.values() for it in lesson.new_items}

    @property
    def patterns(self) -> dict[str, Pattern]:
        return {p.id: p for lesson in sorted(self.lessons.values(), key=lambda l: l.id) for p in lesson.patterns}

    def person(self, person_id: str) -> Person | None:
        return next((p for p in self.persons if p.id == person_id), None)

    def item(self, item_id: str) -> Item:
        return self.items[item_id]

    def same_meaning(self, item_id: str) -> list[str]:
        """Items that mean nearly the same as item_id (`same_as`, read both ways)."""
        out = list(self.items[item_id].same_as)
        out += [i for i, it in self.items.items() if item_id in it.same_as and i not in out]
        return out

    def items_up_to(self, lesson_id: int) -> list[Item]:
        """All items introduced in lessons before and including `lesson_id`."""
        return [it for lid in sorted(self.lessons) if lid <= lesson_id for it in self.lessons[lid].new_items]


def _item(d: dict[str, Any], lesson_id: int) -> Item:
    return Item(
        id=str(d.get("id", "")),
        es=d["es"],
        en=d["en"],
        lesson_id=lesson_id,
        notes=d.get("notes", ""),
        tier=d.get("tier", "core"),
        accept=tuple(d.get("accept", ())),
        say=d.get("say", ""),
        same_as=tuple(d.get("same_as", ())),
        whole_en=(d.get("whole") or {}).get("en", ""),
        whole_es=(d.get("whole") or {}).get("es", ""),
    )


def _pattern(d: dict[str, Any], lesson_id: int) -> Pattern:
    return Pattern(id=str(d["id"]), title=str(d.get("title", "")), lesson_id=lesson_id,
                   forms=tuple((str(k), str(v)) for k, v in (d.get("forms") or {}).items()),
                   items=tuple(map(str, d.get("items") or ())), notes=" ".join(str(d.get("notes", "")).split()),
                   exact=bool(d.get("exact", False)))


def load_lesson(path: Path) -> Lesson:
    d = yaml.safe_load(Path(path).read_text())
    lid = int(d["id"])
    dlg = d.get("dialogue") or {}
    return Lesson(
        id=lid,
        unit=int(d["unit"]),
        title=d.get("title", ""),
        goals=list(d.get("goals") or []),
        new_items=[_item(x, lid) for x in d.get("new_items") or []],
        connected_speech=[
            ConnectedSpeech(x["es"], x["task"], x.get("target", ""), x.get("notes", ""))
            for x in d.get("connected_speech") or []
        ],
        dialogue_setting=dlg.get("setting", ""),
        learner_role=dlg.get("learner_role", ""),
        speakers={str(k): str(v) for k, v in (dlg.get("speakers") or {}).items()},
        dialogue=[DialogueLine(x["speaker"], x["es"], x.get("en", "")) for x in dlg.get("lines") or []],
        review=bool(d.get("review", False)),
        review_lessons=list(d.get("review_items") or []),
        situations=[Situation(x["en"], x["es"], tuple(x.get("accept", ())), x.get("notes", ""))
                    for x in d.get("situations") or []],
        can_do=[str(x) for x in d.get("can_do_check") or []],
        builds=[Build(x["en"], x["es"], x.get("frame", ""), tuple(x.get("accept", ())), x.get("notes", ""))
                for x in d.get("swap_a_word") or []],
        patterns=[_pattern(x, lid) for x in d.get("patterns") or []],
        who_cards=[WhoCard(x["es"], x.get("en", ""), str(x["pattern"]), str(x["who"]), x.get("notes", ""))
                   for x in d.get("who_is_it") or []],
        person_cards=[PersonCard(x["en"], x["es"], str(x["pattern"]), str(x["who"]), x.get("start", ""),
                                 tuple(x.get("accept", ())), x.get("notes", ""))
                      for x in d.get("change_person") or []],
        pronunciation_focus=" ".join(str(d.get("pronunciation_focus", "")).split()),
        sound_examples=[str(x) for x in d.get("sound_examples") or []],
        culture_note=" ".join(str(d.get("culture_note", "")).split()),
        conversation={str(k): (list(map(str, v)) if isinstance(v, list) else str(v))
                      for k, v in (d.get("conversation") or {}).items()},
        raw=d,
    )


def load_course(course_dir: Path) -> Course:
    course_dir = Path(course_dir)
    raw = yaml.safe_load((course_dir / "course.yaml").read_text())
    course = Course(path=course_dir, title=raw.get("title", ""), raw=raw,
                    language_profile=raw.get("language_profile", ""),
                    persons=[Person(str(p["id"]), str(p["en"]), str(p.get("es", ""))) for p in raw.get("persons") or []])
    for f in sorted((course_dir / "lessons").glob("*.yaml")):
        lesson = load_lesson(f)
        course.lessons[lesson.id] = lesson
    if (course_dir / "sounds.yaml").exists():
        course.sounds = yaml.safe_load((course_dir / "sounds.yaml").read_text()) or {}
    return course


def validate(course: Course) -> list[str]:
    """Return a list of problems (empty if the course is valid)."""
    problems: list[str] = []
    seen: dict[str, int] = {}
    for lesson in course.lessons.values():
        for it in lesson.new_items:
            where = f"lesson {lesson.id} item {it.es!r}"
            if not it.id:
                problems.append(f"{where}: missing id")
            elif not ID_PATTERN.match(it.id):
                problems.append(f"{where}: id {it.id!r} must be lowercase ascii words joined by '-'")
            elif it.id in seen:
                problems.append(f"{where}: duplicate id {it.id!r} (first used in lesson {seen[it.id]})")
            else:
                seen[it.id] = lesson.id
            for other in it.same_as:
                if other not in course.items:
                    problems.append(f"{where}: same_as refers to unknown item {other!r}")
            if bool(it.whole_en) != bool(it.whole_es):
                problems.append(f"{where}: whole needs en and es")
            if it.tier not in ("core", "culture"):
                problems.append(f"{where}: unknown tier {it.tier!r}")
        for lid in lesson.review_lessons:
            if lid not in course.lessons:
                problems.append(f"lesson {lesson.id}: review_items refers to missing lesson {lid}")
        for b in lesson.builds:
            if not b.en or not b.es:
                problems.append(f"lesson {lesson.id}: swap_a_word entry needs en and es")
        problems += _validate_forms(course, lesson)
        for cs in lesson.connected_speech:
            if cs.task not in ("count_words", "repeat", "spot"):
                problems.append(f"lesson {lesson.id}: connected_speech task {cs.task!r} unknown")
    return problems


def _validate_forms(course: Course, lesson: Lesson) -> list[str]:
    """Patterns, who-is-it and change-the-person cards: known persons and patterns, and
    each card's sentence has its person's form in it."""
    from langtutor.engine.forms import forms_in  # (forms imports this module)
    problems: list[str] = []
    persons = {p.id for p in course.persons}
    patterns = course.patterns
    for p in lesson.patterns:
        where = f"lesson {lesson.id} pattern {p.id!r}"
        if not ID_PATTERN.match(p.id):
            problems.append(f"{where}: id must be lowercase ascii words joined by '-'")
        if patterns[p.id].lesson_id != lesson.id:
            problems.append(f"{where}: duplicate pattern id (first in lesson {patterns[p.id].lesson_id})")
        problems += [f"{where}: unknown person {who!r}" for who, _ in p.forms if who not in persons]
        for item_id in p.items:
            if item_id not in course.items:
                problems.append(f"{where}: unknown item {item_id!r}")
            elif not [f for pid, f in forms_in(course, course.items[item_id].es, pattern_ids=(p.id,))]:
                problems.append(f"{where}: item {item_id!r} has none of its forms")
    cards = [(f"who_is_it {c.es!r}", c.pattern, c.who, [c.es]) for c in lesson.who_cards]
    cards += [(f"change_person {c.en!r}", c.pattern, c.who, [c.es, *c.accept]) for c in lesson.person_cards]
    for where, pid, who, texts in cards:
        where = f"lesson {lesson.id} {where}"
        p = patterns.get(pid)
        if p is None or p.lesson_id > lesson.id:
            problems.append(f"{where}: pattern {pid!r} isn't introduced by this lesson")
            continue
        if not p.form(who):
            problems.append(f"{where}: pattern {pid!r} has no form for {who!r}")
            continue
        for text in texts:
            found = [f for _, f in forms_in(course, text, pattern_ids=(pid,))]
            if found != [p.form(who)]:
                problems.append(f"{where}: {text!r} should have {p.form(who)!r} (and no other {pid} form), has {found}")
    return problems


def personalise(text: str, name: str | None) -> str:
    """Fill `{name}` placeholders. The learner's name is asked once on first run and
    kept in the local progress store (setting `learner_name`), never in course files."""
    return text.replace("{name}", name) if name else text
