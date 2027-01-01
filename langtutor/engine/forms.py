"""Verb forms by person: the "who?" tables, finding forms in what was said, and the
form-mistake log's numbers.

A pattern (course.Pattern) lists a verb's forms by person (me llamo, te llamas, se
llama...). Persons and their labels come from the course (course.yaml `persons`), so
nothing here is Spanish-specific; matching uses the course language's answer checker.

Research (docs/teaching_research.md, "Forms by person"): explicit teaching of a pattern
helps adults (Norris & Ortega 2000; Spada & Tomita 2010), and for verb endings so does
processing instruction (VanPatten): tasks where only the form tells who it's about.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from langtutor.engine.checking import checker_for
from langtutor.engine.course import Course, Pattern

OUTCOMES = ("right", "mixup", "other")  # form_log.outcome: right form / another form of it / some other miss


@lru_cache(maxsize=8)
def _checker(profile: str) -> Any:
    return checker_for(profile)


def _key_words(course: Course, text: str, exact: bool = False) -> list[str]:
    # Spelling, not the checker's sound key: that merges estás and está (a final s
    # softens in Venezuelan speech), and the person is exactly what differs. Accents are
    # ignored unless the pattern says `exact` (the possessive tu isn't the pronoun tú).
    return _checker(course.language_profile).normalise(text.replace("...", " ").replace("…", " "),
                                                       keep_accents=exact).split()


def forms_in(course: Course, text: str, pattern_ids: tuple[str, ...] | None = None) -> list[tuple[str, str]]:
    """(pattern id, form) for each form found in `text`, in order, longest match first
    (se llaman before se llama). Matched as whole words, accents ignored."""
    words = {False: _key_words(course, text), True: _key_words(course, text, exact=True)}
    candidates: list[tuple[list[str], str, str, bool]] = []
    for p in course.patterns.values():
        if pattern_ids is not None and p.id not in pattern_ids:
            continue
        for form in dict.fromkeys(f for _, f in p.forms):
            candidates.append((_key_words(course, form, p.exact), p.id, form, p.exact))
    candidates.sort(key=lambda c: -len(c[0]))
    found: list[tuple[int, str, str]] = []
    used: set[int] = set()
    for key, pid, form, exact in candidates:
        n = len(key)
        for start in range(len(words[exact]) - n + 1):
            span = set(range(start, start + n))
            if words[exact][start:start + n] == key and not span & used:
                used |= span
                found.append((start, pid, form))
    return [(pid, form) for _, pid, form in sorted(found)]


def item_form(course: Course, item_id: str) -> tuple[str, str] | None:
    """The (pattern id, form) an item's cards test, if a pattern lists the item."""
    for p in course.patterns.values():
        if item_id in p.items:
            found = forms_in(course, course.items[item_id].es, pattern_ids=(p.id,))
            if found:
                return found[0]
    return None


def mixup(course: Course, pattern_id: str, expected: str, responses: list[str]) -> str | None:
    """Another form of the pattern said in place of `expected` ("me llamo" for se llama),
    or None (the expected form was said, or no form of it at all)."""
    for text in responses:
        found = [f for _, f in forms_in(course, text or "", pattern_ids=(pattern_id,))]
        if expected in found:
            return None
        other = next((f for f in found if f != expected), None)
        if other:
            return other
    return None


def persons_for(course: Course, pattern: Pattern, form: str) -> list[str]:
    """Person ids that use `form`, in the course's order (se llama: usted, él / ella)."""
    order = [p.id for p in course.persons]
    return sorted((who for who, f in pattern.forms if f == form), key=lambda w: order.index(w) if w in order else 99)


def who_label(course: Course, pattern: Pattern, form: str, spanish: bool = False) -> str:
    """ "he / she / you, polite" for se llama: every person the form is for."""
    labels = []
    for who in persons_for(course, pattern, form):
        person = course.person(who)
        labels.append((person.es if spanish else person.en) if person else who)
    return " / ".join(labels)


def choices(course: Course, pattern: Pattern) -> list[tuple[str, str]]:
    """Who-is-it choices: (form, label), one per distinct form, in person order. Persons
    sharing a form share a choice: the form can't tell them apart."""
    out: list[tuple[str, str]] = []
    for _, form in pattern.forms:
        if form not in [f for f, _ in out]:
            out.append((form, who_label(course, pattern, form)))
    return out


def table(course: Course, pattern: Pattern) -> list[dict[str, Any]]:
    """The pattern's rows: {who, who_es, form, parts: [{text, strong}]}; `strong` marks
    what changes from person to person (me/te/se, and the ending after the shared stem)."""
    distinct = list(dict.fromkeys(f for _, f in pattern.forms))
    split = [f.split() for f in distinct]
    same_length = len({len(s) for s in split}) == 1
    rows = []
    for who, form in pattern.forms:
        person = course.person(who)
        parts: list[dict[str, Any]] = []
        for n, word in enumerate(form.split()):
            if n:
                parts.append({"text": " ", "strong": False})
            column = [s[n] for s in split] if same_length else []
            stem = _common_prefix(column) if column else ""
            if column and len(set(column)) == 1:
                parts.append({"text": word, "strong": False})
            elif 2 <= len(stem) < len(word):
                parts += [{"text": stem, "strong": False}, {"text": word[len(stem):], "strong": True}]
            else:
                parts.append({"text": word, "strong": True})
        rows.append({"who": person.en if person else who, "who_es": person.es if person else "",
                     "form": form, "parts": parts})
    return rows


def _common_prefix(words: list[str]) -> str:
    first = min(words, key=len)
    n = 0
    while n < len(first) and all(w[n] == first[n] for w in words):
        n += 1
    return first[:n]


def stats(course: Course, rows: list[Any]) -> dict[str, Any]:
    """Form-log rows -> per pattern id: {"title", "forms": {"te llamas (tú)": "4 of 5"},
    "mixups": ["me llamo for se llama (2)"], "other_misses": n}. First tries only (as logged)."""
    out: dict[str, Any] = {}
    for r in rows:
        p = course.patterns.get(r["pattern"])
        if p is None:
            continue
        entry = out.setdefault(p.id, {"title": p.title, "forms": {}, "mixups": {}, "other_misses": 0})
        label = f"{r['expected']} ({who_label(course, p, r['expected'], spanish=True)})"
        right, total = entry["forms"].get(label, (0, 0))
        entry["forms"][label] = (right + (r["outcome"] == "right"), total + 1)
        if r["outcome"] == "mixup" and r["said"]:
            k = f"{r['said']} for {r['expected']}"
            entry["mixups"][k] = entry["mixups"].get(k, 0) + 1
        elif r["outcome"] == "other":
            entry["other_misses"] += 1
    for entry in out.values():
        right, total = map(sum, zip(*entry["forms"].values()))
        entry["right"] = f"{right} of {total} ({round(100 * right / total)}%)"
        entry["forms"] = {k: f"{a} of {b}" for k, (a, b) in entry["forms"].items()}
        entry["mixups"] = [f"{k} ({n})" if n > 1 else k for k, n in
                           sorted(entry["mixups"].items(), key=lambda kv: -kv[1])]
    return out
