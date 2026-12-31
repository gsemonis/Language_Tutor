"""Turn what happened in a review into an FSRS rating (the learner never grades themselves).

| What happened                                    | Rating |
|--------------------------------------------------|--------|
| wrong, or needed the answer                      | Again  |
| correct, but only after a hint or a second try   | Hard   |
| correct first try                                | Good   |
| correct first try, faster than the learner's own | Easy   |
|   usual time, and (spoken) pronunciation close   |        |
|   to the native reference                        |        |

Speed-based Easy stays off until enough latency data exists (first ~2 weeks).
See docs/engine_design.md, section 3.
"""

from __future__ import annotations

from dataclasses import dataclass

from fsrs import Rating

# Pronunciation is "close to native" when the learner's overall score is within this many
# points of the native reference, and no sound is this many points below the same sound
# in the reference. Starting values; tune from logs.
PRON_OVERALL_TOLERANCE = 5.0
PRON_SOUND_GAP = 30.0


@dataclass
class Attempt:
    correct: bool  # final outcome of the step
    tries: int = 1  # answers given before it was correct (1 = first try)
    hint_used: bool = False
    answer_revealed: bool = False
    latency_ms: int | None = None  # end of prompt -> start of answer
    spoken: bool = True
    pron_close: bool | None = None  # None = not scored


def pron_close_to_native(
    learner_overall: float,
    native_overall: float,
    learner_sounds: list[list[float]] | None = None,
    native_sounds: list[list[float]] | None = None,
) -> bool:
    """Compare a learner's pronunciation scores with a native reference for the same text.

    `*_sounds` are per-word lists of per-sound accuracy scores, in order. Sounds are only
    compared where the word and sound counts line up (otherwise just the overall score).
    """
    if learner_overall < native_overall - PRON_OVERALL_TOLERANCE:
        return False
    if learner_sounds and native_sounds and len(learner_sounds) == len(native_sounds):
        for lw, nw in zip(learner_sounds, native_sounds):
            if len(lw) == len(nw) and any(n - l > PRON_SOUND_GAP for l, n in zip(lw, nw)):
                return False
    return True


def infer_rating(a: Attempt, fast_ms: float | None = None, speed_enabled: bool = False) -> Rating:
    """fast_ms: answers quicker than this count as fast (the learner's own fastest quarter)."""
    if not a.correct or a.answer_revealed:
        return Rating.Again
    if a.tries > 1 or a.hint_used:
        return Rating.Hard
    fast = (
        speed_enabled
        and fast_ms is not None
        and a.latency_ms is not None
        and a.latency_ms < fast_ms
    )
    if fast and (not a.spoken or a.pron_close is True):
        return Rating.Easy
    return Rating.Good
