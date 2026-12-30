"""The answer-checking pipeline shared by every language.

Pipeline (docs/engine_design.md, section 5):
  1. normalise (case, punctuation, accents)
  2. exact or accepted match                       -> correct
     (typed: also a spelling slip the language lets pass, such as n for ñ)
  3. same letters ignoring spaces ("epa lechamo")  -> correct   (Whisper splits slang oddly)
  4. numbers written as digits ("6" for seis, "0414" for cero cuatro catorce), then the
     same sound under the language's rules, then letters read as sounds ("S. D." for
     "es de")                                      -> correct   (spoken answers only)
  5. close (one word off, or similar enough)       -> near_miss
  6. nothing usable                                -> unclear   (ask again, not counted)
  7. otherwise                                     -> wrong

Typed answers that differ only in accents are correct, with a note showing the accents.
Expected texts may hold alternatives ("encantado / encantada") and placeholders
("me llamo...", "¿cómo se dice ... en español?"), where "..." matches anything.

A checker only judges text, and explains itself in codes: the lesson turns those into
sentences in the learner's language.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Protocol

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
    note: str = ""  # a code for something worth telling the learner about `matched`: accents, enye
    differing: list[str] = field(default_factory=list)  # expected words the learner missed or changed
    rule: str = ""  # which step decided (exact, accept, spaces, phonetic, near, ...)

    @property
    def correct(self) -> bool:
        return self.verdict is Verdict.CORRECT


class AnswerChecker(Protocol):
    """What the lesson engine needs: is this response right for that text?"""

    def check(self, expected: str, response: str, *, accept: tuple[str, ...] = (),
              spoken: bool = True) -> CheckResult: ...


class BaseChecker:
    """The pipeline with neutral steps. A language overrides the ones marked "Language step"."""

    # Language step: words for numbers, normalised, and their digits.
    number_words: ClassVar[dict[str, str]] = {}

    def strip_accents(self, text: str) -> str:
        """Language step: letters without accents. Override to keep a letter such as ñ."""
        return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))

    def typed_slip(self, form: str, response: str) -> str:
        """Language step: the code of a spelling slip that doesn't make a typed answer
        wrong, or "". Both texts are normalised."""
        return ""

    def sound_key(self, text: str) -> str:
        """Language step: texts with the same key sound the same. `text` is normalised."""
        return text

    def letter_sounds(self, text: str) -> str:
        """Language step: `text` with letters written by speech recognition ("s d") replaced
        by the sounds they stand for ("es de"). `text` is normalised."""
        return text

    def check(self, expected: str, response: str, *, accept: tuple[str, ...] = (),
              spoken: bool = True) -> CheckResult:
        resp = self.normalise(response or "")
        if not resp:
            return CheckResult(Verdict.UNCLEAR, rule="empty")

        forms = [(a, "exact") for a in _alternatives(expected)] + [(a, "accept") for a in accept]

        for form, rule in forms:
            if self.matches(self.normalise(form), resp):
                note = ""
                if not spoken:
                    with_accents = self.normalise(form, keep_accents=True)
                    if "…" not in with_accents and self.normalise(response, keep_accents=True) != with_accents:
                        note = "accents"
                return CheckResult(Verdict.CORRECT, matched=form, note=note, rule=rule)

        if not spoken:
            for form, _ in forms:
                slip = self.typed_slip(self.normalise(form), resp)
                if slip:
                    return CheckResult(Verdict.CORRECT, matched=form, note=slip, rule=slip)

        for form, _ in forms:
            if self.matches(self.normalise(form).replace(" ", ""), resp.replace(" ", "")):
                return CheckResult(Verdict.CORRECT, matched=form, rule="spaces")

        if spoken:
            for form, _ in forms:
                exp_digits = self._digits(self.normalise(form))
                # Digits written by speech recognition ("0414"), or a long number said another
                # way: "cero cuatro uno cuatro" is cero cuatro catorce digit by digit. Not for
                # short numbers: "uno dos" isn't doce.
                if (any(c.isdigit() for c in resp) or re.search(r"\d{4}", exp_digits)) and \
                        self.matches(exp_digits, self._digits(resp)):
                    return CheckResult(Verdict.CORRECT, matched=form, rule="numbers")

        if spoken:
            for form, _ in forms:
                exp_key, resp_key = self.sound_key(self.normalise(form)), self.sound_key(resp)
                if self.matches(exp_key, resp_key) or self.matches(exp_key.replace(" ", ""), resp_key.replace(" ", "")):
                    return CheckResult(Verdict.CORRECT, matched=form, rule="phonetic")

        if spoken:
            # Speech recognition writes a short answer it can't place as letters: "S. D." for
            # "es de" (the teacher's own clip too). Read the letters as the sounds they stand for.
            said = self.letter_sounds(resp)
            if said != resp:
                for form, _ in forms:
                    exp_key, said_key = self.sound_key(self.normalise(form)), self.sound_key(said)
                    if self.matches(exp_key, said_key):
                        return CheckResult(Verdict.CORRECT, matched=form, rule="letters")
                resp = said  # "S. T." is then a near miss on "es te", not wrong

        return self._closest([form for form, _ in forms], resp, spoken)

    def _closest(self, forms: list[str], resp: str, spoken: bool) -> CheckResult:
        """Not right: a near miss or wrong, compared with the form it's closest to."""
        best_form, best_score, best_diff = "", 0.0, []
        for form in forms:
            exp = _strip_placeholder(self.normalise(form))
            a, b = (self.sound_key(exp), self.sound_key(resp)) if spoken else (exp, resp)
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

    def normalise(self, text: str, keep_accents: bool = False) -> str:
        t = text.lower()
        if not keep_accents:
            t = self.strip_accents(t)
        t = t.replace("...", " … ").replace("…", " … ")
        t = re.sub(r"[^\w\s…]", " ", t)
        return re.sub(r"\s+", " ", t).strip()

    @staticmethod
    def matches(pattern_text: str, response: str) -> bool:
        """Equality, where '…' in the pattern matches any words (including none)."""
        if "…" not in pattern_text:
            return pattern_text == response
        parts = [re.escape(p.strip()) for p in pattern_text.split("…")]
        regex = r"\s*(?:.*?)\s*".join(parts)
        return re.fullmatch(regex.strip(), response) is not None

    def _digits(self, text: str) -> str:
        """Number words as digits, and digit groups run together: speech recognition writes
        "cero cuatro catorce, quince" as "0414 15" or "0414-15". Input is normalised."""
        out: list[str] = []
        for w in (self.number_words.get(w, w) for w in text.split()):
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


def _strip_placeholder(text: str) -> str:
    return re.sub(r"\s*…\s*", " ", text).strip()
