"""Language profiles: which speech engines, models and voices a language uses.

A profile lives in languages/<code>.yaml. Adding a language = adding a
profile plus a course; no code changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

LANGUAGES_DIR = Path("languages")


@dataclass
class LanguageProfile:
    code: str  # e.g. "es-VE"
    name: str  # e.g. "Spanish (Venezuela)"
    language: str  # ISO code for speech-to-text, e.g. "es"
    instruction_language: str  # language the tutor explains in, e.g. "en"
    course: Path
    stt: dict[str, Any]
    tts: dict[str, Any]
    pronunciation: dict[str, Any] = field(default_factory=dict)
    tutor: dict[str, Any] = field(default_factory=dict)  # notes for the LLM tutor (dialect, ...)
    texting: dict[str, Any] = field(default_factory=dict)  # short forms, voice notes (the texting exercise)

    @property
    def slow_speed(self) -> float:
        return float(self.tts.get("slow_speed", 0.75))

    def voices(self, role: str, engine: str) -> list[str]:
        """All engine-specific voice ids for a role. A role maps to one voice
        or, for rotation (e.g. "listening"), to a list of voices."""
        v = self.tts.get("voices", {}).get(role, {}).get(engine)
        if v is None:
            return []
        return [v] if isinstance(v, str) else list(v)

    def voice(self, role: str, engine: str, variant: int = 0) -> str | None:
        """One voice for a role; `variant` picks from a pool (wraps around)."""
        vs = self.voices(role, engine)
        return vs[variant % len(vs)] if vs else None


def load_profile(code: str, languages_dir: Path = LANGUAGES_DIR) -> LanguageProfile:
    path = languages_dir / f"{code}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return LanguageProfile(
        code=data["code"],
        name=data["name"],
        language=data["language"],
        instruction_language=data.get("instruction_language", "en"),
        course=Path(data["course"]),
        stt=data["stt"],
        tts=data["tts"],
        pronunciation=data.get("pronunciation", {}),
        tutor=data.get("tutor", {}),
        texting=data.get("texting", {}),
    )
