"""Split a written word into its sounds, to label per-sound pronunciation scores, and
group those sounds into syllables.

Azure's pronunciation assessment scores each sound for Spanish but doesn't name it
(names are en-US only). Spanish spelling maps to sound regularly, so the sounds can be
worked out from the word; when the count doesn't match Azure's, the labels aren't used.

Each language has its own splitter, picked by the profile's `language` code.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass


@dataclass
class Segment:
    letters: str  # how it's written ("ch", "qu", "ho"); "" for a second sound of one letter (x)
    sound: str  # a simple label shared by spellings of the same sound ("b" for b and v)


def _base(c: str) -> str:
    """A vowel without its accent (ñ and ü kept apart)."""
    if c in "ñü":
        return c
    return "".join(ch for ch in unicodedata.normalize("NFD", c) if not unicodedata.combining(ch))


_VOWELS = "aeiou"


def spanish(word: str) -> list[Segment]:
    w = word.lower()
    w = "".join(c for c in w if c.isalpha())
    out: list[Segment] = []
    i = 0
    silent = ""  # a silent h waiting to be attached to the next sound
    while i < len(w):
        c, b = w[i], _base(w[i])
        nxt = _base(w[i + 1]) if i + 1 < len(w) else ""
        after = _base(w[i + 2]) if i + 2 < len(w) else ""
        prev = out[-1].sound if out else ""
        letters, sound, step = c, b, 1
        if b == "h":
            silent += c
            i += 1
            continue
        if b == "c" and nxt == "h":
            letters, sound, step = w[i : i + 2], "ch", 2
        elif b == "l" and nxt == "l":
            letters, sound, step = w[i : i + 2], "y", 2
        elif b == "r" and nxt == "r":
            letters, sound, step = w[i : i + 2], "rr", 2
        elif b == "r":
            sound = "rr" if not out or prev in ("n", "l", "s") else "r"
        elif b == "q" and nxt == "u":
            letters, sound, step = w[i : i + 2], "k", 2
        elif b == "g" and nxt == "u" and after in "ei" and after:
            letters, sound, step = w[i : i + 2], "g", 2
        elif b == "g":
            sound = "j" if nxt and nxt in "ei" else "g"
        elif b == "c":
            sound = "s" if nxt and nxt in "ei" else "k"
        elif b == "z":
            sound = "s"
        elif b == "v":
            sound = "b"
        elif b == "ü":
            sound = "u"
        elif b == "y":
            sound = "i" if i == len(w) - 1 and out else "y"
        elif b == "x":
            out.append(Segment(silent + c, "k"))
            out.append(Segment("", "s"))
            silent = ""
            i += 1
            continue
        elif b == "w":
            sound = "u"
        out.append(Segment(silent + letters, sound))
        silent = ""
        i += step
    if silent and out:
        out[-1].letters += silent
    return out


# Two consonants that start a syllable together (pla-to, o-tro), by sound label.
_ONSETS = {a + b for a in ("p", "b", "f", "k", "g", "t", "d") for b in ("r", "l")} - {"dl"}
_STRONG = "aeo"


def _strong(seg: Segment) -> bool:
    """a, e, o, or an accented i/u (dí-a): a vowel that doesn't glide into its neighbour."""
    return seg.sound in _STRONG or (seg.sound in "iu" and seg.letters[-1:] in "íú")


def spanish_syllables(segs: list[Segment]) -> list[tuple[int, int]]:
    """Syllables as (start, end) sound indexes, end exclusive: chévere -> ché·ve·re.

    The usual rules: weak vowels (i, u) glide into a neighbour (bue·nos, ciu·dad), two
    strong ones split (a·ho·ra); one consonant between vowels starts the next syllable
    (ve·re), of two or more the last starts it (tam·bién), or the last two when they're
    a pair like pr, tr, bl (o·tro)."""
    nuclei: list[list[int]] = []  # runs of vowels that share a syllable
    for i, seg in enumerate(segs):
        if not is_vowel(seg.sound):
            continue
        prev = nuclei[-1][-1] if nuclei else None
        if prev == i - 1 and not (_strong(segs[prev]) and _strong(seg)):
            nuclei[-1].append(i)
        else:
            nuclei.append([i])
    if not nuclei:
        return [(0, len(segs))] if segs else []
    starts = [0]
    for left, right in zip(nuclei, nuclei[1:]):
        gap = right[0] - left[-1] - 1  # consonants between them
        if gap == 0:
            starts.append(right[0])
        elif gap == 1:
            starts.append(right[0] - 1)
        else:
            pair = segs[right[0] - 2].sound + segs[right[0] - 1].sound
            start = right[0] - (2 if pair in _ONSETS else 1)
            if not segs[start].letters:  # the second sound of x (ks): the letter stays whole (me·xi)
                start -= 1
            starts.append(start)
    return [(a, b) for a, b in zip(starts, starts[1:] + [len(segs)])]


SPLITTERS = {"es": spanish}
SYLLABLERS = {"es": spanish_syllables}


def segments(word: str, language: str) -> list[Segment] | None:
    """The word's sounds, or None if this language has no splitter."""
    split = SPLITTERS.get(language)
    return split(word) if split else None


def syllables(segs: list[Segment], language: str) -> list[tuple[int, int]] | None:
    """The sounds grouped into syllables, or None if this language has no rules for it."""
    group = SYLLABLERS.get(language)
    return group(segs) if group else None


def is_vowel(sound: str) -> bool:
    return sound in _VOWELS
