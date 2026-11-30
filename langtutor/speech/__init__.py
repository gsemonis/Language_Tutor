"""Speech layer: build engines from a language profile.

    stt = make_stt(profile)           # SpeechToText
    speaker = Speaker(profile)        # cached TTS with engine fallback
    wav = speaker.say("Buenos días", role="teacher", slow=True)
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from langtutor.profile import LanguageProfile
from langtutor.speech.base import (
    SAMPLE_RATE,
    Audio,
    SpeechToText,
    TextToSpeech,
    Transcript,
    Word,
)

__all__ = [
    "SAMPLE_RATE",
    "Audio",
    "SpeechToText",
    "TextToSpeech",
    "Transcript",
    "Word",
    "make_stt",
    "make_tts",
    "Speaker",
]

log = logging.getLogger(__name__)

CACHE_DIR = Path("cache/tts")


def make_stt(profile: LanguageProfile) -> SpeechToText:
    cfg = profile.stt
    engine = cfg.get("engine", "whisper")
    if engine == "whisper":
        from langtutor.speech.whisper_stt import WhisperSTT

        return WhisperSTT(model=cfg.get("model", "large-v3"))
    raise ValueError(f"Unknown speech-to-text engine: {engine}")


def make_tts(engine: str) -> TextToSpeech:
    if engine == "azure":
        from langtutor.speech.azure_tts import AzureTTS

        return AzureTTS()
    if engine == "piper":
        from langtutor.speech.piper_tts import PiperTTS

        return PiperTTS()
    raise ValueError(f"Unknown text-to-speech engine: {engine}")


class Speaker:
    """Speaks text for a profile's voice roles, caching every clip on disk.

    Engines are tried in the profile's order (e.g. azure, then piper); the
    first one that is available and has a voice for the role is used. Cached
    clips are reused, so lesson audio is generated once.
    """

    def __init__(self, profile: LanguageProfile, cache_dir: Path = CACHE_DIR) -> None:
        self.profile = profile
        self.cache_dir = cache_dir
        self.engines: list[TextToSpeech] = [make_tts(e) for e in profile.tts["engines"]]

    def say(
        self,
        text: str,
        role: str = "teacher",
        slow: bool = False,
        speed: float | None = None,
        engine: str | None = None,
        variant: int = 0,
    ) -> Path:
        """Speak `text` in a role's voice. For roles with a voice pool,
        `variant` selects which voice (0, 1, 2, ... wrapping around), so
        callers can rotate speakers for listening practice."""
        speed = speed if speed is not None else (self.profile.slow_speed if slow else 1.0)
        errors: list[str] = []
        for tts in self.engines:
            if engine and tts.name != engine:
                continue
            voice = self.profile.voice(role, tts.name, variant)
            if not voice:
                errors.append(f"{tts.name}: no voice for role {role!r} in profile")
                continue
            if not tts.available():
                errors.append(f"{tts.name}: not available (missing model or API key)")
                continue
            path = self._cache_path(tts.name, voice, speed, text)
            if path.exists():
                return path
            try:
                return tts.synthesize(text, voice, path, speed=speed)
            except Exception as e:  # fall through to the next engine
                log.warning("%s failed (%s); trying next engine", tts.name, e)
                errors.append(f"{tts.name}: {e}")
        raise RuntimeError(
            f"No text-to-speech engine could speak role {role!r}. " + "; ".join(errors)
        )

    def pool_size(self, role: str) -> int:
        """Number of distinct voices for a role on the first usable engine."""
        for tts in self.engines:
            if tts.available() and self.profile.voices(role, tts.name):
                return len(self.profile.voices(role, tts.name))
        return 0

    def _cache_path(self, engine: str, voice: str, speed: float, text: str) -> Path:
        digest = hashlib.sha1(f"{speed:.2f}|{text}".encode("utf-8")).hexdigest()[:16]
        return self.cache_dir / engine / voice / f"{digest}.wav"
