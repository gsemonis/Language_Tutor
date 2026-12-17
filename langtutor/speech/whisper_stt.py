"""Speech-to-text with faster-whisper (local, GPU).

One Whisper model covers ~100 languages. Pass ``language`` when the expected
language is known (more accurate on short beginner utterances).
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from langtutor.speech.base import SAMPLE_RATE, Audio, Transcript, Word


class WhisperSTT:
    name = "whisper"

    def __init__(
        self,
        model: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
    ) -> None:
        self.model_name = model
        self.model = WhisperModel(model, device=device, compute_type=compute_type)

    def transcribe(self, audio: Audio, language: str | None = None, hint: str | None = None) -> Transcript:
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
            # Expected text as context. Fixes slang ("¡Épale, chamo!") without hiding
            # real mistakes, but can add a made-up trailing word, so the engine only
            # uses it as a second pass (see langtutor/engine/listening.py).
            initial_prompt=hint,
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
        self, audio: Audio, languages: Iterable[str]
    ) -> dict[str, Transcript]:
        """Transcribe the same audio once per forced language, for comparison.

        Caveat: forcing the wrong language can make Whisper *translate* rather
        than fail, sometimes confidently, so scores are only a heuristic.
        """
        if isinstance(audio, (str, Path)):
            audio = decode_audio(str(audio), sampling_rate=SAMPLE_RATE)
        return {lang: self.transcribe(audio, language=lang) for lang in languages}
