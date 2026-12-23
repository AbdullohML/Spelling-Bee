# Third-party notices and source access

Spelling Bee uses PySide6 6.10.3 and dynamically replaceable Qt 6.10.3 libraries. PySide6 and Qt components are available under LGPL-3.0-only, GPL-3.0-only, or commercial terms as described by their upstream notices. The application does not statically link Qt. The PySide6 wheel and matching Qt source releases are identified at the [PySide6 6.10.3 release page](https://pypi.org/project/PySide6/6.10.3/) and [Qt 6.10.3 source downloads](https://download.qt.io/official_releases/qt/6.10/6.10.3/). The LGPL text is available from the [Free Software Foundation](https://www.gnu.org/licenses/lgpl-3.0.txt). Users may replace the bundled Qt and PySide6 DLLs with compatible builds; the bundle remains a one-folder layout to support replacement.

The offline English pronunciation process is eSpeak NG 1.52.0 under GPL-3.0-or-later with additional upstream notices. Its `COPYING` file is included in the application under `licenses/eSpeak-NG/`; the corresponding source archive is distributed alongside the application artifacts. See [ESPEAK-NG-NOTICE.md](ESPEAK-NG-NOTICE.md).

The optional neural English voice uses Piper and additional bundled dependencies. See [PIPER-NOTICE.md](PIPER-NOTICE.md) for provenance and outstanding source and rights verification.

The Windows executable is built with PyInstaller 6.21.0. PyInstaller's bootloader license and notices are available in its [upstream source](https://github.com/pyinstaller/pyinstaller/tree/v6.21.0). The Python interpreter is CPython 3.13 and is distributed under the [Python Software Foundation License](https://docs.python.org/3/license.html).

The matching application source is distributed as `SpellingBee-source.zip`. eSpeak NG source is distributed as `espeak-ng-source.tar.gz`. The PySide6 and Qt source versions above match the bundled runtime; source offers and applicable license obligations must be reviewed before public release.
