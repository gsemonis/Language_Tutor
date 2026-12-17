"""Engine-neutral speech interfaces.

Lesson code only talks to these types. Concrete engines (Whisper, Piper,
Azure, ...) live in sibling modules and are chosen by the language profile,
so swapping models or languages never touches lesson code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Union, runtime_checkable

import numpy as np

SAMPLE_RATE = 16_000  # what speech-to-text engines expect: 16 kHz mono

# A file path, or float32 mono samples at SAMPLE_RATE.
Audio = Union[str, Path, np.ndarray]


# --------------------------------------------------------------------------
# Speech-to-text
# --------------------------------------------------------------------------


@dataclass
class Word:
    start: float  # seconds
    end: float
    text: str
    probability: float  # engine's confidence in this word, 0..1


@dataclass
class Transcript:
    language: str
    # Probability of the language. 1.0 when the language was forced; see
    # `language_probs` from auto-detection for real estimates.
    language_probability: float
    text: str
    words: list[Word]
    # Mean token log-probability (closer to 0 = more confident).
    avg_logprob: float = 0.0
    # Highest "this is not speech" probability among segments.
    no_speech_prob: float = 0.0
    # Top detected languages and probabilities (only when auto-detecting).
    language_probs: list[tuple[str, float]] = field(default_factory=list)

    @property
    def mean_word_probability(self) -> float:
        if not self.words:
            return 0.0
        return float(np.mean([w.probability for w in self.words]))


@runtime_checkable
class SpeechToText(Protocol):
    name: str

    def transcribe(self, audio: Audio, language: str | None = None, hint: str | None = None) -> Transcript:
        """Transcribe audio. `language` is an ISO code such as "es" or "en";
        None lets the engine detect it. `hint` is text the speaker is expected to
        say; engines may use it to bias recognition (e.g. slang) or ignore it."""
        ...


# --------------------------------------------------------------------------
# Text-to-speech
# --------------------------------------------------------------------------


@runtime_checkable
class TextToSpeech(Protocol):
    name: str

    def synthesize(self, text: str, voice: str, out_path: Path, speed: float = 1.0) -> Path:
        """Write speech for `text` to `out_path` as WAV and return the path.

        `voice` is the engine's own voice id (e.g. "es-VE-PaolaNeural").
        `speed` is a multiplier: 1.0 normal, 0.75 slower, 1.2 faster.
        """
        ...

    def available(self) -> bool:
        """True if the engine can be used right now (models present, keys set)."""
        ...
