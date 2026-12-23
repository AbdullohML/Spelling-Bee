"""Stage checksum-pinned Piper assets at build time; never runs in the app."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath


def fetch(url: str, expected: str, destination: Path) -> None:
    print(f"Downloading {url}", flush=True)
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=90) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            output.write(chunk)
    actual = digest.hexdigest()
    if actual != expected:
        raise RuntimeError(f"Checksum mismatch for {url}: {actual}")
    print(f"Verified {destination.name}: {actual}", flush=True)


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    assets = json.loads((root / "packaging/native-assets.json").read_text(encoding="utf-8"))["piper"]
    target = root / "build/piper"
    if target.exists():
        raise RuntimeError(f"Refusing to replace existing directory: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"):
        key, archive_name = "windows", "piper.zip"
    elif sys.platform == "linux" and platform.machine().lower() in ("amd64", "x86_64"):
        key, archive_name = "linux", "piper.tar.gz"
    else:
        raise RuntimeError("Piper staging supports Windows and Linux x64 only")
    with tempfile.TemporaryDirectory(prefix="piper-staging-", dir=target.parent) as temporary:
        stage = Path(temporary)
        archive = stage / archive_name
        fetch(assets[f"{key}_url"], assets[f"{key}_sha256"], archive)
        if key == "windows":
            with zipfile.ZipFile(archive) as package:
                for name in package.namelist():
                    parts = PurePosixPath(name).parts
                    if not parts or parts[0] != "piper" or ".." in parts or "\\" in name or ":" in name:
                        raise RuntimeError(f"Unsafe Piper archive member: {name}")
                package.extractall(stage)
        else:
            with tarfile.open(archive, "r:gz") as package:
                package.extractall(stage, filter="data")
        destination = stage / "piper"
        if not destination.is_dir():
            raise RuntimeError("Piper archive has no runtime directory")
        model = destination / "en_US-ljspeech-high.onnx"
        fetch(assets["model_url"], assets["model_sha256"], model)
        fetch(assets["config_url"], assets["config_sha256"], Path(str(model) + ".json"))
        if not (destination / ("piper.exe" if key == "windows" else "piper")).is_file():
            raise RuntimeError("Piper executable is missing")
        shutil.move(str(destination), str(target))
    print(f"Staged Piper in {target}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, tarfile.TarError, zipfile.BadZipFile) as exc:
        print(f"Piper staging failed: {exc}", file=sys.stderr)
        sys.exit(1)
