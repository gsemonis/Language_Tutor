"""The learner's recordings: kept for tuning the checks (e.g. finding out why a word is
misheard), compressed after each review lesson so they stay small.

Answers are saved as 16 kHz WAV (what speech recognition and scoring read). After a
review lesson, every WAV in the recordings folder becomes Ogg Opus at 24 kbit/s: about
a tenth of the size and still clear speech. To analyse one later, convert it back with
ffmpeg (langtutor.server.app.to_16k_wav does this).

    python -m langtutor.recordings          # compress now
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_DIR = Path(os.environ.get("LANGTUTOR_RECORDINGS", "output/recordings/web"))
BITRATE = "24k"


def compress(folder: Path = DEFAULT_DIR) -> tuple[int, int, int]:
    """WAV -> Ogg Opus for every recording under `folder`. Returns (files, bytes before,
    bytes after). A WAV is deleted only once its Ogg file is written and not empty."""
    files = before = after = 0
    for wav in sorted(folder.rglob("*.wav")):
        ogg = wav.with_suffix(".ogg")
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-c:a", "libopus",
                            "-b:a", BITRATE, "-application", "voip", str(ogg)], check=True)
        except (subprocess.CalledProcessError, OSError) as e:
            log.warning("couldn't compress %s: %s", wav, e)
            ogg.unlink(missing_ok=True)
            continue
        if ogg.stat().st_size == 0:
            ogg.unlink()
            continue
        st = wav.stat()
        os.utime(ogg, (st.st_atime, st.st_mtime))  # keep when it was said: lesson times use it
        files += 1
        before += wav.stat().st_size
        after += ogg.stat().st_size
        wav.unlink()
    if files:
        log.info("compressed %d recordings: %.1f MB -> %.1f MB", files, before / 1e6, after / 1e6)
    return files, before, after


if __name__ == "__main__":
    n, b, a = compress()
    print(f"Compressed {n} recordings: {b / 1e6:.1f} MB -> {a / 1e6:.1f} MB")
