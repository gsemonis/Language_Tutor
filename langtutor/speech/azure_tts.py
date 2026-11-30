"""Cloud text-to-speech with Azure AI Speech (REST API).

Needs AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (e.g. "eastus") in the
environment or in .env. Use an F0 (free) resource to stay at $0: it includes
0.5M characters/month of standard neural voices (HD voices are not included).

Venezuelan voices: es-VE-PaolaNeural (F), es-VE-SebastianNeural (M).
"""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

from dotenv import load_dotenv

OUTPUT_FORMAT = "riff-24khz-16bit-mono-pcm"  # WAV


class AzureTTSError(RuntimeError):
    pass


class AzureTTS:
    name = "azure"

    def __init__(self, key: str | None = None, region: str | None = None) -> None:
        load_dotenv()
        self.key = key or os.environ.get("AZURE_SPEECH_KEY")
        self.region = region or os.environ.get("AZURE_SPEECH_REGION")

    def available(self) -> bool:
        return bool(self.key and self.region)

    @staticmethod
    def ssml(text: str, voice: str, speed: float = 1.0) -> str:
        # Voice names start with their locale, e.g. "es-VE-PaolaNeural" -> "es-VE".
        locale = "-".join(voice.split("-")[:2])
        rate = f"{(speed - 1) * 100:+.0f}%"
        return (
            f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{locale}'>"
            f"<voice name='{voice}'><prosody rate='{rate}'>{escape(text)}</prosody></voice>"
            "</speak>"
        )

    def synthesize(self, text: str, voice: str, out_path: Path, speed: float = 1.0) -> Path:
        if not self.available():
            raise AzureTTSError("Set AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (e.g. in .env)")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        req = urllib.request.Request(
            f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1",
            data=self.ssml(text, voice, speed).encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": self.key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": OUTPUT_FORMAT,
                "User-Agent": "langtutor",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                out_path.write_bytes(resp.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise AzureTTSError(f"Azure TTS HTTP {e.code}: {e.reason} {detail}") from e
        except urllib.error.URLError as e:
            raise AzureTTSError(f"Azure TTS unreachable: {e.reason}") from e
        return out_path
