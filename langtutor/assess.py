"""Command-line test tool for pronunciation scoring (Azure).

Say the given text; Azure scores it against that text.

Examples:
    python -m langtutor.assess "Hola, buenos días" --record 4
    python -m langtutor.assess "Me llamo Gabriel" clip.wav
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from langtutor.profile import load_profile
from langtutor.speech.azure_pronunciation import AzurePronunciation, PronunciationResult
from langtutor.transcribe import record


def to_16k_wav(src: Path, dst: Path) -> Path:
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(dst)],
        check=True,
    )
    return dst


def show(r: PronunciationResult, reference: str) -> None:
    print(f"\nExpected:   {reference}")
    print(f"Recognised: {r.recognized}")
    print(
        f"Scores (0-100): pronunciation {r.pronunciation:.0f} | accuracy {r.accuracy:.0f} | "
        f"fluency {r.fluency:.0f} | completeness {r.completeness:.0f}"
    )
    print("\nWord             accuracy  error            phoneme scores")
    for w in r.words:
        phon = " ".join(f"{p.phoneme or '?'}:{p.accuracy:.0f}" for p in w.phonemes)
        flag = "  <-- low" if w.accuracy < 60 else ""
        print(f"  {w.word:<16} {w.accuracy:>5.0f}    {w.error_type:<16} {phon}{flag}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text", help="what the learner is supposed to say")
    ap.add_argument("audio", nargs="?", help="audio file (any format ffmpeg reads)")
    ap.add_argument("--record", type=float, metavar="SECONDS", help="record from the mic instead")
    ap.add_argument("--profile", default="es-VE", help="language profile in languages/ (default: es-VE)")
    args = ap.parse_args()

    if not args.audio and not args.record:
        ap.error("give an audio file or --record SECONDS")

    locale = load_profile(args.profile).pronunciation.get("locale", "es-MX")
    assessor = AzurePronunciation()

    with tempfile.TemporaryDirectory() as tmp:
        if args.record:
            print(f'Say: "{args.text}"')
            path = record(args.record)
        else:
            path = to_16k_wav(Path(args.audio), Path(tmp) / "in.wav")
        result = assessor.assess(path, args.text, locale)

    show(result, args.text)
    raw_path = (Path(args.audio) if args.audio else path).with_suffix(".assessment.json")
    raw_path.write_text(json.dumps(result.raw, ensure_ascii=False, indent=2))
    print(f"\nFull Azure response: {raw_path}")


if __name__ == "__main__":
    main()
