"""Command-line test tool for text-to-speech.

Examples:
    python -m langtutor.speak "Buenos días, chamo"
    python -m langtutor.speak "Buenos días" --slow --play
    python -m langtutor.speak "Good morning" --role english
    python -m langtutor.speak "¿Qué más?" --engine piper
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path

from langtutor.profile import load_profile
from langtutor.speech import Speaker


def play(path: Path) -> None:
    """Play through the desktop audio server (PipeWire or PulseAudio), else ALSA."""
    for player in ("pw-play", "paplay", "aplay"):
        if shutil.which(player):
            subprocess.run([player, str(path)], check=True)
            return
    print("No audio player found (pw-play, paplay or aplay); open the file above instead.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text")
    ap.add_argument("--profile", default="es-VE", help="language profile (default: es-VE)")
    ap.add_argument("--role", default="teacher", help="voice role: teacher, partner, english")
    ap.add_argument("--slow", action="store_true", help="use the profile's slow speed")
    ap.add_argument("--speed", type=float, help="explicit speed multiplier (e.g. 0.8)")
    ap.add_argument("--engine", help="force an engine: azure or piper")
    ap.add_argument("--play", action="store_true", help="play the result")
    args = ap.parse_args()

    speaker = Speaker(load_profile(args.profile))
    path = speaker.say(args.text, role=args.role, slow=args.slow, speed=args.speed, engine=args.engine)
    print(path)
    if args.play:
        play(path)


if __name__ == "__main__":
    main()
