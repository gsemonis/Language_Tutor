"""Local text-to-speech with Piper (offline, free, robotic-but-clear).

Voices are ONNX files in models/piper/<voice>.onnx (+ .onnx.json), from
https://huggingface.co/rhasspy/piper-voices. Used as the offline fallback.
"""

from __future__ import annotations

import wave
from pathlib import Path

from piper import PiperVoice, SynthesisConfig


class PiperTTS:
    name = "piper"

    def __init__(self, voices_dir: str | Path = "models/piper") -> None:
        self.voices_dir = Path(voices_dir)
        self._voices: dict[str, PiperVoice] = {}

    def _voice(self, voice: str) -> PiperVoice:
        if voice not in self._voices:
            path = self.voices_dir / f"{voice}.onnx"
            if not path.exists():
                raise FileNotFoundError(f"Piper voice not found: {path}")
            self._voices[voice] = PiperVoice.load(path)
        return self._voices[voice]

    def available(self) -> bool:
        return self.voices_dir.is_dir() and any(self.voices_dir.glob("*.onnx"))

    def synthesize(self, text: str, voice: str, out_path: Path, speed: float = 1.0) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # Piper's length_scale stretches duration: >1 is slower.
        config = SynthesisConfig(length_scale=1.0 / speed)
        with wave.open(str(out_path), "wb") as wav:
            self._voice(voice).synthesize_wav(text, wav, syn_config=config)
        return out_path
