"""Local mic recording and playback for the CLI test tools.

Uses the desktop audio server (PipeWire: pw-record / pw-play) when present, so
the mic and headphones chosen in system settings are used. Falls back to
sounddevice (raw ALSA) otherwise. The web app will do audio in the browser;
this is only for command-line testing.
"""

from __future__ import annotations

import shutil
import signal
import subprocess
import time
import wave
from pathlib import Path

import numpy as np

from langtutor.speech.base import SAMPLE_RATE


def record(path: Path, seconds: float, device: int | str | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if device is None and shutil.which("pw-record"):
        proc = subprocess.Popen(
            ["pw-record", "--rate", str(SAMPLE_RATE), "--channels", "1", "--format", "s16", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(seconds)
        proc.send_signal(signal.SIGINT)  # lets pw-record finalise the WAV header
        proc.wait(timeout=5)
        return path

    import sounddevice as sd

    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1,
                   dtype="float32", device=device)
    sd.wait()
    pcm = (np.clip(audio[:, 0], -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())
    return path


def play(path: Path) -> None:
    if shutil.which("pw-play"):
        subprocess.run(["pw-play", str(path)], check=True)
        return

    import sounddevice as sd

    with wave.open(str(path), "rb") as w:
        frames = w.readframes(w.getnframes())
        rate, channels = w.getframerate(), w.getnchannels()
    sd.play(np.frombuffer(frames, dtype=np.int16).reshape(-1, channels), rate)
    sd.wait()


def levels(path: Path) -> tuple[float, float]:
    """(peak dBFS, RMS dBFS) of a 16-bit WAV, to check the mic level."""
    with wave.open(str(path), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if x.size == 0:
        return float("-inf"), float("-inf")
    peak = float(np.abs(x).max())
    rms = float(np.sqrt(np.mean(x**2)))
    to_db = lambda v: 20 * np.log10(max(v, 1e-9))
    return to_db(peak), to_db(rms)


def level_report(path: Path) -> str:
    peak, rms = levels(path)
    note = ""
    if peak > -0.5:
        note = "  <-- clipping: lower the mic input volume"
    elif peak < -30:
        note = "  <-- very quiet: raise the mic input volume or move closer"
    return f"Mic level: peak {peak:.1f} dBFS, average {rms:.1f} dBFS{note}"
