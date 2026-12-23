"""Reproducible Windows x64 one-folder build for Spelling Bee."""

from __future__ import annotations

import os
from pathlib import Path
import PySide6

root = Path(SPECPATH).resolve().parent
espeak_root = Path(os.environ["ESPEAK_DIRECTORY"]).resolve()
espeak_source = Path(os.environ["ESPEAK_SOURCE_DIRECTORY"]).resolve()
piper_root = Path(os.environ["PIPER_DIRECTORY"]).resolve()
package = Path("spelling_bee/resources/native/espeak-ng")
espeak_executable = espeak_root / "espeak-ng.exe"
copying = espeak_source / "COPYING"

if not espeak_executable.is_file() or not (espeak_root / "espeak-ng-data").is_dir():
    raise SystemExit("Verified eSpeak NG executable and data directory are required")
if not copying.is_file():
    raise SystemExit("Matching eSpeak NG COPYING file is required")
if not (piper_root / "piper.exe").is_file() or not (piper_root / "en_US-ljspeech-high.onnx").is_file():
    raise SystemExit("Verified Piper executable and English voice model are required")

binaries = []
datas = [
    (str(root / "spelling_bee/resources/words.csv"), "spelling_bee/resources"),
    (str(root / "packaging/THIRD-PARTY-NOTICES.md"), "licenses"),
    (str(root / "packaging/ESPEAK-NG-NOTICE.md"), "licenses"),
    (str(root / "packaging/PIPER-NOTICE.md"), "licenses"),
    (str(root / "packaging/PIPER-LICENSE.txt"), "licenses"),
    (str(root / "packaging/PIPER-PHONEMIZE-LICENSE.txt"), "licenses"),
    (str(root / "packaging/ONNXRUNTIME-LICENSE.txt"), "licenses"),
    (str(root / "packaging/native-assets.json"), "licenses"),
    (str(copying), "licenses/eSpeak-NG"),
]

for path in espeak_root.rglob("*"):
    if not path.is_file():
        continue
    relative = path.relative_to(espeak_root)
    target = str(package / relative.parent)
    entry = (str(path), target)
    if path.suffix.lower() in (".exe", ".dll"):
        binaries.append(entry)
    else:
        datas.append(entry)

for path in piper_root.rglob("*"):
    if not path.is_file():
        continue
    relative = path.relative_to(piper_root)
    target = str(Path("spelling_bee/resources/native/piper") / relative.parent)
    entry = (str(path), target)
    if path.suffix.lower() in (".exe", ".dll"):
        binaries.append(entry)
    else:
        datas.append(entry)

qt_plugins = Path(PySide6.__file__).resolve().parent / "Qt/plugins"
for category in ("platforms", "texttospeech", "multimedia"):
    folder = qt_plugins / category
    if not folder.is_dir():
        continue
    for path in folder.rglob("*"):
        if path.is_file():
            binaries.append((str(path), str(Path("PySide6/Qt/plugins") / category / path.relative_to(folder).parent)))

a = Analysis(
    [str(root / "packaging/launcher.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=["PySide6.QtMultimedia", "PySide6.QtTextToSpeech"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "pytestqt"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
application_exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SpellingBee",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    application_exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SpellingBee",
)
