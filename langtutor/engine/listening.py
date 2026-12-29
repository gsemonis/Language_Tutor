"""Hear and check a spoken answer: speech-to-text plus the answer check, with a second chance.

1. Transcribe without a hint and check. If correct, done.
2. Otherwise transcribe again with the expected text as a hint and check. If that's
   correct, accept it (rescues slang like "¡Épale, chamo!", which Whisper mishears
   without context). If not, keep the first pass's result.

Tests on real recordings showed the hint never turned a wrong or nearly-right answer
into a correct one, but it can add made-up trailing words ("¡Gracias!", "N."), always
with low confidence. So the hinted pass is only a second chance, and low-confidence
words at its end are dropped before checking.

Speech-to-text decides *what* was said. Azure pronunciation scoring only grades *how*:
its own transcript is steered by the reference text, so it isn't used for checking.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from langtutor.engine.checking import AnswerChecker, CheckResult
from langtutor.speech.base import Audio, SpeechToText, Transcript

TAIL_MIN_PROBABILITY = 0.5  # made-up endings seen so far scored 0.00-0.49


@dataclass
class HeardAnswer:
    result: CheckResult
    transcript: Transcript
    used_hint: bool  # True if the hinted second pass decided the result
    first_text: str  # what the first (unhinted) pass heard, for the log


def hear_and_check(
    stt: SpeechToText,
    audio: Audio,
    expected: str,
    *,
    checker: AnswerChecker,
    accept: tuple[str, ...] = (),
    language: str = "es",
) -> HeardAnswer:
    first = stt.transcribe(audio, language=language)
    first_result = checker.check(expected, first.text, accept=accept, spoken=True)
    if first_result.correct or first_result.verdict.value == "unclear":
        return HeardAnswer(first_result, first, False, first.text)

    hint = expected.split(" / ")[0].replace("...", "").strip()
    second = _trim_unsure_tail(stt.transcribe(audio, language=language, hint=hint))
    second_result = checker.check(expected, second.text, accept=accept, spoken=True)
    if second_result.correct:
        return HeardAnswer(second_result, second, True, first.text)
    return HeardAnswer(first_result, first, False, first.text)


def _trim_unsure_tail(t: Transcript) -> Transcript:
    """Drop low-confidence words from the end (hint-induced made-up endings)."""
    words = list(t.words)
    while words and words[-1].probability < TAIL_MIN_PROBABILITY:
        words.pop()
    if len(words) == len(t.words) or not words:
        return t
    return replace(t, words=words, text=" ".join(w.text for w in words))
