import os
import subprocess

from langtutor import recordings


def test_compress_replaces_wav_with_smaller_ogg(tmp_path):
    folder = tmp_path / "session-1"
    folder.mkdir()
    wav = folder / "step-001-1.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2",
                    "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav)], check=True)
    os.utime(wav, (1_700_000_000, 1_700_000_000))
    n, before, after = recordings.compress(tmp_path)
    assert n == 1 and after < before / 4
    assert not wav.exists() and wav.with_suffix(".ogg").exists()
    assert wav.with_suffix(".ogg").stat().st_mtime == 1_700_000_000  # when it was said: lesson times use it
    assert recordings.compress(tmp_path) == (0, 0, 0)  # nothing left to do


def test_a_broken_file_is_kept(tmp_path):
    bad = tmp_path / "broken.wav"
    bad.write_bytes(b"not audio")
    assert recordings.compress(tmp_path)[0] == 0
    assert bad.exists() and not bad.with_suffix(".ogg").exists()
