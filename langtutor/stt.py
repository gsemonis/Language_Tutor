"""Speech-to-text with faster-whisper.

One Whisper model handles every language. Pass ``language="es"`` or ``"en"``
when the expected language is known (more accurate, especially on short
beginner utterances), or ``None`` to let Whisper detect it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Union

import numpy as np
from faster_whisper import WhisperModel

SAMPLE_RATE = 16_000  # Whisper expects 16 kHz mono audio

Audio = Union[str, Path, np.ndarray]


@dataclass
class Word:
    start: float  # seconds
    end: float
    text: str
    probability: float  # Whisper's confidence in this word, 0..1


@dataclass
class Transcript:
    language: str
    # Probability of the language. When the language was forced this is 1.0;
    # see `language_probs` from auto-detection for real estimates.
    language_probability: float
    text: str
    words: list[Word]
    # Mean token log-probability over all segments (closer to 0 = more confident).
    avg_logprob: float
    # Highest "this is not speech" probability among the segments.
    no_speech_prob: float
    # Top detected languages and probabilities (only filled when auto-detecting).
    language_probs: list[tuple[str, float]] = field(default_factory=list)

    @property
    def mean_word_probability(self) -> float:
        if not self.words:
            return 0.0
        return float(np.mean([w.probability for w in self.words]))


class Transcriber:
    """Loads a Whisper model once and transcribes audio with it."""

    def __init__(
        self,
        model: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
    ) -> None:
        self.model_name = model
        self.model = WhisperModel(model, device=device, compute_type=compute_type)

    def transcribe(self, audio: Audio, language: str | None = None) -> Transcript:
        if isinstance(audio, Path):
            audio = str(audio)
        segments, info = self.model.transcribe(
            audio,
            language=language,
            word_timestamps=True,
            beam_size=5,
            # Don't let earlier text steer later text: we want what was said,
            # not what the model expects to come next.
            condition_on_previous_text=False,
            vad_filter=True,
        )
        segments = list(segments)  # transcription runs lazily until consumed

        words = [
            Word(w.start, w.end, w.word.strip(), w.probability)
            for s in segments
            for w in (s.words or [])
        ]
        total_tokens = sum(len(s.tokens) for s in segments)
        avg_logprob = (
            sum(s.avg_logprob * len(s.tokens) for s in segments) / total_tokens
            if total_tokens
            else float("-inf")
        )
        language_probs: list[tuple[str, float]] = []
        if language is None and info.all_language_probs:
            language_probs = sorted(info.all_language_probs, key=lambda x: -x[1])[:5]

        return Transcript(
            language=info.language,
            language_probability=info.language_probability,
            text=" ".join(s.text.strip() for s in segments).strip(),
            words=words,
            avg_logprob=avg_logprob,
            no_speech_prob=max((s.no_speech_prob for s in segments), default=1.0),
            language_probs=language_probs,
        )

    def transcribe_each(
        self, audio: Audio, languages: Iterable[str] = ("es", "en")
    ) -> dict[str, Transcript]:
        """Transcribe the same audio once per forced language, for comparison.

        Caveat: forcing the wrong language can make Whisper *translate* rather
        than fail, sometimes with fairly high confidence, so treat the scores as
        a heuristic rather than proof of which language was spoken.
        """
        if isinstance(audio, (str, Path)):
            # Decode once instead of once per language.
            from faster_whisper.audio import decode_audio

            audio = decode_audio(str(audio), sampling_rate=SAMPLE_RATE)
        return {lang: self.transcribe(audio, language=lang) for lang in languages}
