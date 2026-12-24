"""Pronunciation assessment with Azure AI Speech (REST API for short audio).

Scores a recording against the text the learner was asked to say. Needs
AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (e.g. in .env). Audio must be 16 kHz
16-bit mono WAV, under 60 s (what the server saves from the browser).

Spanish is available only as es-MX and es-ES. Per the docs, locales other than
en-US get a score per phoneme but not the phoneme's name.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


class AzurePronunciationError(RuntimeError):
    pass


@dataclass
class PhonemeScore:
    phoneme: str  # may be empty for locales without phoneme names
    accuracy: float


@dataclass
class WordScore:
    word: str
    accuracy: float
    error_type: str  # None, Mispronunciation, Omission, Insertion, ...
    phonemes: list[PhonemeScore] = field(default_factory=list)


@dataclass
class PronunciationResult:
    recognized: str
    accuracy: float
    fluency: float
    completeness: float
    pronunciation: float
    words: list[WordScore]
    raw: dict[str, Any]


def _scores(d: dict[str, Any]) -> dict[str, Any]:
    # Newer responses nest scores under "PronunciationAssessment"; older ones put them inline.
    return d.get("PronunciationAssessment", d)


class AzurePronunciation:
    def __init__(self, key: str | None = None, region: str | None = None) -> None:
        load_dotenv()
        self.key = key or os.environ.get("AZURE_SPEECH_KEY", "")
        self.region = region or os.environ.get("AZURE_SPEECH_REGION", "")

    def available(self) -> bool:
        return bool(self.key and self.region)

    def assess(self, audio: Path, reference_text: str, locale: str = "es-MX") -> PronunciationResult:
        if not self.available():
            raise AzurePronunciationError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (e.g. in .env)")

        config = {
            "ReferenceText": reference_text,
            "GradingSystem": "HundredMark",
            "Granularity": "Phoneme",
            "Dimension": "Comprehensive",
            "EnableMiscue": True,
        }
        query = urllib.parse.urlencode({"language": locale, "format": "detailed"})
        req = urllib.request.Request(
            f"https://{self.region}.stt.speech.microsoft.com/speech/recognition/"
            f"conversation/cognitiveservices/v1?{query}",
            data=Path(audio).read_bytes(),
            headers={
                "Ocp-Apim-Subscription-Key": self.key,
                "Content-Type": "audio/wav; codecs=audio/pcm; samplerate=16000",
                "Accept": "application/json",
                "Pronunciation-Assessment": base64.b64encode(json.dumps(config).encode()).decode(),
                "User-Agent": "langtutor",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise AzurePronunciationError(f"Azure HTTP {e.code}: {e.reason} {detail}") from e
        except urllib.error.URLError as e:
            raise AzurePronunciationError(f"Azure unreachable: {e.reason}") from e

        if raw.get("RecognitionStatus") != "Success" or not raw.get("NBest"):
            raise AzurePronunciationError(f"Nothing recognised: {raw.get('RecognitionStatus')}")

        best = raw["NBest"][0]
        s = _scores(best)
        words = []
        for w in best.get("Words", []):
            ws = _scores(w)
            words.append(
                WordScore(
                    word=w.get("Word", ""),
                    accuracy=ws.get("AccuracyScore", 0.0),
                    error_type=ws.get("ErrorType", "None"),
                    phonemes=[
                        PhonemeScore(p.get("Phoneme", ""), _scores(p).get("AccuracyScore", 0.0))
                        for p in w.get("Phonemes", [])
                    ],
                )
            )
        return PronunciationResult(
            recognized=best.get("Display", ""),
            accuracy=s.get("AccuracyScore", 0.0),
            fluency=s.get("FluencyScore", 0.0),
            completeness=s.get("CompletenessScore", 0.0),
            pronunciation=s.get("PronScore", 0.0),
            words=words,
            raw=raw,
        )
