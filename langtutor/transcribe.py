"""Command-line test tool for speech-to-text.

Examples:
    python -m langtutor.transcribe clip.wav --lang es
    python -m langtutor.transcribe clip.wav --lang both     # es and en, compared
    python -m langtutor.transcribe --record 5 --lang auto   # 5 s from the mic
    python -m langtutor.transcribe --list-devices
"""

from __future__ import annotations

import argparse
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from langtutor.profile import load_profile
from langtutor.speech import SAMPLE_RATE, Transcript
from langtutor.speech.whisper_stt import WhisperSTT

RECORDINGS_DIR = Path("output/recordings")


def record(seconds: float, device: int | str | None = None) -> Path:
    import sounddevice as sd

    print(f"Recording {seconds:g} s... speak now.")
    audio = sd.rec(
        int(seconds * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        device=device,
    )
    sd.wait()
    print("Done.")

    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    path = RECORDINGS_DIR / f"rec_{datetime.now():%Y%m%d_%H%M%S}.wav"
    pcm = (np.clip(audio[:, 0], -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())
    print(f"Saved {path}")
    return path


def show(t: Transcript, label: str) -> None:
    print(f"\n=== {label} ===")
    print(f"Text: {t.text or '(nothing)'}")
    if t.language_probs:
        probs = ", ".join(f"{lang} {p:.2f}" for lang, p in t.language_probs)
        print(f"Detected languages: {probs}")
    print(
        f"Mean word prob: {t.mean_word_probability:.2f}   "
        f"avg logprob: {t.avg_logprob:.2f}   no-speech: {t.no_speech_prob:.2f}"
    )
    for w in t.words:
        flag = "  <-- low" if w.probability < 0.5 else ""
        print(f"  {w.start:6.2f}-{w.end:6.2f}  {w.probability:.2f}  {w.text}{flag}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio", nargs="?", help="audio file (any format ffmpeg reads)")
    ap.add_argument("--record", type=float, metavar="SECONDS", help="record from the mic instead")
    ap.add_argument("--device", help="input device index or name (see --list-devices)")
    ap.add_argument("--list-devices", action="store_true", help="list audio devices and exit")
    ap.add_argument("--profile", default="es-VE", help="language profile in languages/ (default: es-VE)")
    ap.add_argument("--lang", help="es, en, auto, or both (default: the profile's language)")
    ap.add_argument("--model", help="Whisper model (default: the profile's model)")
    args = ap.parse_args()

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return

    if args.record:
        device = int(args.device) if args.device and args.device.isdigit() else args.device
        audio_path = record(args.record, device)
    elif args.audio:
        audio_path = Path(args.audio)
    else:
        ap.error("give an audio file or --record SECONDS")

    profile = load_profile(args.profile)
    model = args.model or profile.stt.get("model", "large-v3")
    lang_arg = args.lang or profile.language

    t0 = time.perf_counter()
    stt = WhisperSTT(model)
    print(f"Loaded {model} in {time.perf_counter() - t0:.1f} s")

    t0 = time.perf_counter()
    if lang_arg == "both":
        langs = (profile.language, profile.instruction_language)
        for lang, t in stt.transcribe_each(audio_path, langs).items():
            show(t, f"forced {lang}")
    else:
        lang = None if lang_arg == "auto" else lang_arg
        t = stt.transcribe(audio_path, language=lang)
        show(t, "auto-detect" if lang is None else f"forced {lang}")
    print(f"\nTranscribed in {time.perf_counter() - t0:.2f} s")


if __name__ == "__main__":
    main()
