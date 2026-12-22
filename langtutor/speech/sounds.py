"""Split a written word into its sounds, to label per-sound pronunciation scores.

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


SPLITTERS = {"es": spanish}


def segments(word: str, language: str) -> list[Segment] | None:
    """The word's sounds, or None if this language has no splitter."""
    split = SPLITTERS.get(language)
    return split(word) if split else None


def is_vowel(sound: str) -> bool:
    return sound in _VOWELS
