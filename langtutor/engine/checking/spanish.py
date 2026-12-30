"""Spanish answer checking: the steps of the pipeline that depend on the language."""

from __future__ import annotations

import re

from langtutor.engine.checking.base import BaseChecker


class SpanishChecker(BaseChecker):
    """Latin American Spanish: c (before e, i) and z sound like s."""

    number_words = {w: str(n) for n, w in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
        "dieciseis diecisiete dieciocho diecinueve veinte".split())}

    # How a letter written by speech recognition sounds: Whisper writes "S" for "es" and "D"
    # for "de". Vowels and y are left alone: they're Spanish words (a, o, e, u, y).
    letter_sound = {**{c: "e" + c for c in "flmns"}, **{c: c + "e" for c in "bdgptv"}, "c": "se", "z": "se"}

    def letter_sounds(self, text: str) -> str:
        # Only whole words made of such letters ("s", "sd"): a short run of consonants
        # isn't a Spanish word.
        def said(w: str) -> str:
            if len(w) <= 3 and all(c in self.letter_sound for c in w):
                return " ".join(self.letter_sound[c] for c in w)
            return w
        return " ".join(said(w) for w in text.split())

    def strip_accents(self, text: str) -> str:
        """ñ is kept: it's a letter, not an n with an accent."""
        text = text.replace("ñ", "\0").replace("Ñ", "\0")
        return super().strip_accents(text).replace("\0", "ñ")

    def typed_slip(self, form: str, response: str) -> str:
        # Typed on a keyboard without ñ: "manana" for "mañana" is a spelling slip, not a miss.
        return "enye" if self.matches(form.replace("ñ", "n"), response.replace("ñ", "n")) else ""

    def sound_key(self, text: str) -> str:
        words = [w if w == "…" else self._word_key(w) for w in text.split()]
        # n before p, b or m is said as m, also across words: "con permiso" ~ "compermiso", "un beso" ~ "um beso"
        return re.sub(r"n(?= ?[pbm])", "m", " ".join(words))

    def _word_key(self, w: str) -> str:
        w = w.replace("ch", "\1")  # protect ch before dropping h
        w = w.replace("h", "")  # silent h
        w = w.replace("\1", "ch")
        w = w.replace("v", "b").replace("ll", "y").replace("z", "s")
        w = re.sub(r"c(?=[ei])", "s", w)
        w = w.replace("qu", "k")
        w = re.sub(r"c(?=[aou]|$|[^aeiouh])", "k", w)
        w = re.sub(r"g(?=[ei])", "j", w)
        return w.replace("x", "ks")


class VenezuelanChecker(SpanishChecker):
    """Adds what Venezuelans soften in everyday speech."""

    def _word_key(self, w: str) -> str:
        w = super()._word_key(w)
        w = re.sub(r"ado$", "ao", w)  # cansado ~ cansao
        return re.sub(r"s(?=[^aeiou]|$)", "", w)  # s before a consonant or at the end weakens
