"""Answer checking: compare a learner's response with the expected Spanish.

Pipeline (docs/engine_design.md, section 5):
  1. normalise (case, punctuation, accents; ñ is kept, it's a letter)
  2. exact or accepted match                       -> correct
  3. same letters ignoring spaces ("epa lechamo")  -> correct   (Whisper splits slang oddly)
  4. same sound under Spanish/Venezuelan rules     -> correct   (spoken answers only)
     (and numbers written as digits: "6" for seis, "0414" for cero cuatro catorce)
  5. close (one word off, or similar enough)       -> near_miss
  6. nothing usable                                -> unclear   (ask again, not counted)
  7. otherwise                                     -> wrong

Typed answers that differ only in accents are correct, with a note showing the accents.
Expected texts may hold alternatives ("encantado / encantada") and placeholders
("me llamo...", "¿cómo se dice ... en español?"), where "..." matches anything.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

NEAR_MISS_SIMILARITY = 0.8


class Verdict(str, Enum):
    CORRECT = "correct"
    NEAR_MISS = "near_miss"
    UNCLEAR = "unclear"
    WRONG = "wrong"


@dataclass
class CheckResult:
    verdict: Verdict
    matched: str = ""  # which expected form matched (or was closest)
    note: str = ""  # e.g. accent reminder for typed answers
    differing: list[str] = field(default_factory=list)  # expected words the learner missed or changed
    rule: str = ""  # which step decided (exact, accept, spaces, phonetic, near, ...)

    @property
    def correct(self) -> bool:
        return self.verdict is Verdict.CORRECT


def strip_accents(text: str) -> str:
    text = text.replace("ñ", "\0").replace("Ñ", "\0")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text.replace("\0", "ñ")


def normalise(text: str, keep_accents: bool = False) -> str:
    t = text.lower()
    if not keep_accents:
        t = strip_accents(t)
    t = t.replace("...", " … ").replace("…", " … ")
    t = re.sub(r"[^\w\s…]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_VOWEL = "aeiou"


def phonetic(text: str) -> str:
    """Collapse spellings that sound the same in (Venezuelan) Spanish. Input is normalised."""
    words = []
    for w in text.split():
        if w == "…":
            words.append(w)
            continue
        w = w.replace("ch", "\1")  # protect ch before dropping h
        w = w.replace("h", "")  # silent h
        w = w.replace("\1", "ch")
        w = w.replace("v", "b").replace("ll", "y").replace("z", "s")
        w = re.sub(r"c(?=[ei])", "s", w)
        w = w.replace("qu", "k")
        w = re.sub(r"c(?=[aou]|$|[^aeiouh])", "k", w)
        w = re.sub(r"g(?=[ei])", "j", w)
        w = w.replace("x", "ks")
        w = re.sub(r"ado$", "ao", w)  # cansado ~ cansao
        w = re.sub(r"s(?=[^aeiou]|$)", "", w)  # Venezuelan: s before a consonant or at the end weakens
        words.append(w)
    # n before p, b or m is said as m, also across words: "con permiso" ~ "compermiso", "un beso" ~ "um beso"
    return re.sub(r"n(?= ?[pbm])", "m", " ".join(words))


_NUMBERS = {w: str(n) for n, w in enumerate(
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
    "dieciseis diecisiete dieciocho diecinueve veinte".split())}


def _digits(text: str) -> str:
    """Number words as digits, and digit groups run together: speech recognition writes
    "cero cuatro catorce, quince" as "0414 15" or "0414-15". Input is normalised."""
    words = [_NUMBERS.get(w, w) for w in text.split()]
    out: list[str] = []
    for w in words:
        if out and w.isdigit() and out[-1].isdigit():
            out[-1] += w
        else:
            out.append(w)
    return " ".join(out)


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _alternatives(expected: str) -> list[str]:
    return [a.strip() for a in expected.split(" / ") if a.strip()]


def _matches(pattern_text: str, response: str) -> bool:
    """Equality, where '…' in the pattern matches any words (including none)."""
    if "…" not in pattern_text:
        return pattern_text == response
    parts = [re.escape(p.strip()) for p in pattern_text.split("…")]
    regex = r"\s*(?:.*?)\s*".join(parts)
    return re.fullmatch(regex.strip(), response) is not None


def _strip_placeholder(text: str) -> str:
    return re.sub(r"\s*…\s*", " ", text).strip()


def check(expected: str, response: str, *, accept: tuple[str, ...] = (), spoken: bool = True) -> CheckResult:
    resp = normalise(response or "")
    if not resp:
        return CheckResult(Verdict.UNCLEAR, rule="empty")

    forms = [(a, "exact") for a in _alternatives(expected)] + [(a, "accept") for a in accept]

    for form, rule in forms:
        if _matches(normalise(form), resp):
            note = ""
            if not spoken:
                with_accents = normalise(form, keep_accents=True)
                if "…" not in with_accents and normalise(response, keep_accents=True) != with_accents:
                    note = f"Correct! With accents it's written: {form}"
            return CheckResult(Verdict.CORRECT, matched=form, note=note, rule=rule)

    if not spoken:
        # Typed on a keyboard without ñ: "manana" for "mañana" is a spelling slip, not a miss.
        for form, _ in forms:
            if _matches(normalise(form).replace("ñ", "n"), resp.replace("ñ", "n")):
                return CheckResult(Verdict.CORRECT, matched=form, rule="enye",
                                   note=f"Correct! It's written with ñ: {form}")

    for form, _ in forms:
        if _matches(normalise(form).replace(" ", ""), resp.replace(" ", "")):
            return CheckResult(Verdict.CORRECT, matched=form, rule="spaces")

    if spoken and any(c.isdigit() for c in resp):
        for form, _ in forms:
            if _matches(_digits(normalise(form)), _digits(resp)):
                return CheckResult(Verdict.CORRECT, matched=form, rule="numbers")

    if spoken:
        for form, _ in forms:
            exp_ph, resp_ph = phonetic(normalise(form)), phonetic(resp)
            if _matches(exp_ph, resp_ph) or _matches(exp_ph.replace(" ", ""), resp_ph.replace(" ", "")):
                return CheckResult(Verdict.CORRECT, matched=form, rule="phonetic")

    best_form, best_score, best_diff = "", 0.0, []
    for form, _ in forms:
        exp = _strip_placeholder(normalise(form))
        a, b = (phonetic(exp), phonetic(resp)) if spoken else (exp, resp)
        score = difflib.SequenceMatcher(None, a, b).ratio()
        ew, rw = exp.split(), resp.split()
        sm = difflib.SequenceMatcher(None, ew, rw)
        diff = [w for tag, i1, i2, _, _ in sm.get_opcodes() if tag != "equal" for w in ew[i1:i2]]
        word_edits = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")
        if len(ew) > 1 and word_edits <= 1:
            score = max(score, NEAR_MISS_SIMILARITY)  # one word off in a phrase
        if len(exp) >= 3 and _edit_distance(exp, resp) <= 1:
            score = max(score, NEAR_MISS_SIMILARITY)  # a one-letter slip (typo, ñ typed as n)
        if score > best_score:
            best_form, best_score, best_diff = form, score, diff
    if best_score >= NEAR_MISS_SIMILARITY:
        return CheckResult(Verdict.NEAR_MISS, matched=best_form, differing=best_diff, rule="near")
    return CheckResult(Verdict.WRONG, matched=best_form, differing=best_diff, rule="none")
