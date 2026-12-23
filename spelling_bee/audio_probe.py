"""Standalone offline synthesis check used by Windows packaging CI."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path


def bundled_espeak() -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / "native" / "espeak-ng" / "espeak-ng.exe"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--disable-native", action="store_true")
    parser.add_argument("--word", default="extraordinary")
    args = parser.parse_args(argv)
    if not args.self_test:
        parser.error("--self-test is required")
    executable = bundled_espeak()
    if not executable.is_file():
        print(f"Bundled eSpeak NG executable is missing: {executable}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="spelling-bee-audio-") as folder:
        output = Path(folder) / "probe.wav"
        data_path = executable.parent
        completed = subprocess.run([str(executable), f"--path={data_path}", "-v", "en-us", "--stdin", "-w", str(output)],
                                   input=args.word.encode("utf-8"), capture_output=True, timeout=15, check=False)
        if completed.returncode != 0 or not output.is_file():
            print(completed.stderr.decode("utf-8", errors="replace"), file=sys.stderr)
            return 3
        try:
            with wave.open(str(output), "rb") as audio:
                if audio.getnframes() < 1 or audio.getframerate() < 8000 or audio.getcomptype() != "NONE":
                    return 4
                print(f"offline PCM generated: {audio.getnframes()} frames at {audio.getframerate()} Hz")
        except (OSError, wave.Error):
            return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
