"""Nonblocking local pronunciation using neural, native and fallback voices."""

from __future__ import annotations

import os
import shutil
import wave
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtTextToSpeech import QTextToSpeech, QVoice

PIPER_VOICE = "Piper: American English (LJSpeech)"


def valid_pcm_wave(path: Path) -> bool:
    try:
        with wave.open(str(path), "rb") as source:
            return source.getnchannels() in (1, 2) and source.getsampwidth() in (1, 2, 3, 4) and source.getframerate() >= 8000 and 0 < source.getnframes() <= source.getframerate() * 30 and source.getcomptype() == "NONE" and path.stat().st_size <= 10_000_000
    except (OSError, EOFError, wave.Error):
        return False


def store_override(source: Path, data_root: Path) -> str:
    """Copy a short PCM WAV into profile storage and return its safe relative key."""
    source = Path(source)
    if not valid_pcm_wave(source):
        raise ValueError("Choose a PCM WAV recording no longer than 30 seconds")
    folder = Path(data_root) / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    key = f"audio/{uuid4().hex}.wav"
    destination = Path(data_root) / key
    shutil.copyfile(source, destination)
    return key


def resolve_override(data_root: Path, key: str | None) -> Path | None:
    if not key:
        return None
    if not key.startswith("audio/") or Path(key).is_absolute() or ".." in Path(key).parts or Path(key).name != key.split("/", 1)[1]:
        raise ValueError("Invalid audio override key")
    path = Path(data_root) / key
    if not valid_pcm_wave(path):
        raise ValueError("Audio override is missing or invalid")
    return path


class Speaker(QObject):
    """Speak or replay one word without blocking Qt's event loop."""

    busyChanged = Signal(bool)
    finished = Signal()
    error = Signal(str)

    def __init__(self, *, data_root: Path, engine: QTextToSpeech | None = None,
                 espeak: Path | None = None, parent: QObject | None = None,
                 timeout_ms: int = 15000, use_native: bool = True,
                 effect_factory=QSoundEffect, voice: str = "Auto", rate: float = 0.0,
                 piper: Path | None = None, piper_model: Path | None = None):
        super().__init__(parent)
        self.data_root = Path(data_root)
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.engine = engine if engine is not None else self._english_engine(voice) if use_native else None
        self.espeak = Path(espeak) if espeak else self._find_espeak()
        native = Path(os.environ.get("SPELLING_BEE_PIPER_DIR", Path(__file__).resolve().parent / "resources" / "native" / "piper"))
        self.piper = Path(piper) if piper else native / ("piper.exe" if __import__("os").name == "nt" else "piper")
        self.piper_model = Path(piper_model) if piper_model else native / "en_US-ljspeech-high.onnx"
        self._selected_voice = voice
        self.effect: QSoundEffect | None = None
        self._effect_factory = effect_factory
        self.process = QProcess(self)
        self.process.started.connect(self._write_process_input)
        self.process.finished.connect(self._process_finished)
        self.process.errorOccurred.connect(self._process_error)
        self._stopping_process = False
        self._queued_process: tuple[Path, list[str], str] | None = None
        self._stopped_output: Path | None = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(timeout_ms)
        self.timer.timeout.connect(self._timed_out)
        self._using_native = False
        self._using_piper = False
        if self.engine is not None:
            self.engine.errorOccurred.connect(self._native_error)
            self.engine.stateChanged.connect(self._native_state)
        self._generation = 0
        self._busy = False
        self._temp_wav: Path | None = None
        self._pending_text = ""
        self._current_text = ""
        self._current_rate = 0.0
        self.default_rate = max(-0.35, min(0.25, float(rate)))

    @staticmethod
    def _english_engine(preferred_voice: str = "Auto") -> QTextToSpeech | None:
        for name in QTextToSpeech.availableEngines():
            if name == "mock":
                continue
            try:
                engine = QTextToSpeech(name)
                voices = [voice for voice in engine.availableVoices() if voice.locale().name().lower().startswith("en")]
                if voices:
                    selected = next((v for v in voices if v.name() == preferred_voice), None)
                    preferred = selected or next((v for v in voices if v.locale().name().lower().startswith("en_us")), voices[0])
                    engine.setVoice(preferred)
                    return engine
                engine.deleteLater()
            except RuntimeError:
                continue
        return None

    @staticmethod
    def _find_espeak() -> Path | None:
        bundled = Path(__file__).resolve().parent / "resources" / "native" / "espeak-ng" / ("espeak-ng.exe" if __import__("os").name == "nt" else "espeak-ng")
        located = shutil.which("espeak-ng")
        if bundled.is_file():
            return bundled
        return Path(located) if located else None

    @property
    def is_busy(self) -> bool:
        return self._busy

    def voices(self) -> tuple[QVoice, ...]:
        return tuple(self.engine.availableVoices()) if self.engine is not None else ()

    def neural_voices(self) -> tuple[str, ...]:
        config = Path(str(self.piper_model) + ".json")
        return (PIPER_VOICE,) if self.piper.is_file() and self.piper_model.is_file() and config.is_file() else ()

    @property
    def selected_voice(self) -> str:
        return self._selected_voice

    def set_voice(self, name: str) -> bool:
        """Select a bundled neural or installed English voice."""
        if name in self.neural_voices():
            self._selected_voice = name
            return True
        if name == "Auto":
            self._selected_voice = name
        if self.engine is None:
            return name == "Auto"
        voices = [voice for voice in self.engine.availableVoices()
                  if voice.locale().name().lower().startswith("en")]
        if name == "Auto":
            selected = next((voice for voice in voices
                             if voice.locale().name().lower().startswith("en_us")),
                            voices[0] if voices else None)
        else:
            selected = next((voice for voice in voices if voice.name() == name), None)
        if selected is None:
            return name == "Auto" and not voices
        self.engine.setVoice(selected)
        self._selected_voice = name
        return True

    def _set_busy(self, value: bool) -> None:
        if self._busy != value:
            self._busy = value
            self.busyChanged.emit(value)

    def _play_effect(self, path: Path) -> None:
        if self.effect is None:
            self.effect = self._effect_factory(self)
            self.effect.statusChanged.connect(self._effect_status)
            self.effect.playingChanged.connect(self._effect_playing)
        self.effect.setSource(QUrl.fromLocalFile(str(path.resolve())))
        self.effect.play()

    def play(self, text: str, wav_path: Path | None = None, rate: float | None = None) -> None:
        if not text.strip() and wav_path is None:
            self.error.emit("There is no word to pronounce")
            return
        self.stop()
        self._generation += 1
        rate = self.default_rate if rate is None else rate
        self._set_busy(True)
        if wav_path is not None:
            path = Path(wav_path)
            if not valid_pcm_wave(path):
                self.error.emit("The pronunciation recording is not a valid PCM WAV file")
                self._try_native_or_fallback(text, rate)
                return
            self._play_effect(path)
            return
        self._try_native_or_fallback(text, rate)

    def _try_native_or_fallback(self, text: str, rate: float) -> None:
        self._current_text, self._current_rate = text, rate
        if self.neural_voices() and self._selected_voice in ("Auto", PIPER_VOICE):
            self._synthesize_piper(text, rate)
            return
        if self.engine is not None:
            self._using_native = True
            self.engine.setRate(max(-0.35, min(0.25, float(rate))))
            self.engine.setVolume(1.0)
            self.engine.say(text)
            self.timer.start()
            return
        self._synthesize(text, rate)

    def _start_process(self, executable: Path, args: list[str], text: str) -> None:
        if self._stopping_process or self.process.state() != QProcess.ProcessState.NotRunning:
            self._queued_process = (executable, args, text)
            self.timer.start()
            return
        self._pending_text = text
        self.process.start(str(executable), args)
        self.timer.start()

    def _start_queued_process(self) -> None:
        if self._stopping_process or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        request = self._queued_process
        self._queued_process = None
        if request is not None and self._busy:
            self._start_process(*request)

    def _finish_stopped_process(self) -> None:
        self._stopping_process = False
        if self._stopped_output is not None:
            try:
                self._stopped_output.unlink(missing_ok=True)
            except OSError:
                pass
            self._stopped_output = None
        QTimer.singleShot(0, self._start_queued_process)

    def _synthesize_piper(self, text: str, rate: float) -> None:
        self._using_native = False
        self._using_piper = True
        self._temp_wav = self.data_root / f"speech-{uuid4().hex}.wav"
        length = 1.0 / (1.0 + max(-0.35, min(0.25, float(rate))))
        self._start_process(self.piper, ["--model", str(self.piper_model), "--output_file", str(self._temp_wav),
                                          "--length_scale", str(length), "--espeak_data", str(self.piper.parent / "espeak-ng-data")], text)

    def _native_error(self, *_args: object) -> None:
        if not self._busy:
            return
        self._using_native = False
        self.engine.stop()
        if self.espeak is not None and self.espeak.is_file():
            self._synthesize(self._current_text, self._current_rate)
        else:
            self._fail("The installed voice failed and no offline fallback is available")

    def _native_state(self, state: QTextToSpeech.State) -> None:
        if self._busy and self._using_native and state == QTextToSpeech.State.Ready:
            self.timer.stop()
            self._set_busy(False)
            self.finished.emit()

    def _synthesize(self, text: str, rate: float) -> None:
        self._using_native = False
        self._using_piper = False
        if self.espeak is None or not self.espeak.is_file():
            self._fail("No offline English voice or eSpeak NG fallback is available")
            return
        output = self.data_root / f"speech-{uuid4().hex}.wav"
        self._temp_wav = output
        speed = round(175 + max(-0.35, min(0.25, rate)) * 120)
        args = ["--path=" + str(self.espeak.parent), "-v", "en-us", "-s", str(speed), "--stdin", "-w", str(output)]
        self._start_process(self.espeak, args, text)

    def _write_process_input(self) -> None:
        if not self._busy or self._stopping_process:
            return
        self.process.write(self._pending_text.encode("utf-8"))
        self._pending_text = ""
        self.process.closeWriteChannel()

    def _process_finished(self, code: int, _status: QProcess.ExitStatus) -> None:
        if self._stopping_process:
            self._finish_stopped_process()
            return
        if not self._busy:
            return
        self.timer.stop()
        if code != 0 or self._temp_wav is None or not valid_pcm_wave(self._temp_wav):
            if self._using_piper:
                self._cleanup()
                self._synthesize(self._current_text, self._current_rate)
                return
            self._fail("Offline pronunciation could not create valid audio")
            return
        self._play_effect(self._temp_wav)

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if self._stopping_process:
            if error == QProcess.ProcessError.FailedToStart:
                self._finish_stopped_process()
            return
        if error == QProcess.ProcessError.Crashed:
            return  # The finished signal handles the failed process once.
        if self._busy and self.process.state() == QProcess.ProcessState.NotRunning:
            if self._using_piper:
                self._cleanup()
                self.timer.stop()
                self._using_piper = False
                generation = self._generation
                def fallback() -> None:
                    if self._busy and self._generation == generation:
                        self._synthesize(self._current_text, self._current_rate)
                QTimer.singleShot(0, fallback)
                return
            self._fail("Offline pronunciation engine failed")

    def _effect_status(self) -> None:
        if self._busy and self.effect is not None and self.effect.status() == QSoundEffect.Status.Error:
            self._fail("Audio playback failed. Check the speakers and try again.")

    def _effect_playing(self) -> None:
        if self._busy and self.effect is not None and not self.effect.isPlaying() and self.effect.status() == QSoundEffect.Status.Ready:
            self.timer.stop()
            self._cleanup()
            self._set_busy(False)
            self.finished.emit()

    def _timed_out(self) -> None:
        if self._busy:
            if self._using_piper:
                self._cancel_process()
                self._cleanup()
                self._synthesize(self._current_text, self._current_rate)
                return
            self.process.kill()
            if self.effect is not None:
                self.effect.stop()
            self._fail("Pronunciation timed out")

    def _fail(self, message: str) -> None:
        self.timer.stop()
        self._using_native = False
        self._using_piper = False
        self._cancel_process()
        if self.effect is not None:
            self.effect.stop()
        self._cleanup()
        self._set_busy(False)
        self.error.emit(message)

    def _cleanup(self) -> None:
        if self._temp_wav is not None:
            try:
                self._temp_wav.unlink(missing_ok=True)
            except OSError:
                pass
            self._temp_wav = None

    def _cancel_process(self) -> None:
        self._queued_process = None
        if self.process.state() != QProcess.ProcessState.NotRunning:
            if not self._stopping_process:
                self._stopped_output = self._temp_wav
                self._stopping_process = True
                self.process.kill()

    def stop(self) -> None:
        self._generation += 1
        self.timer.stop()
        self._using_native = False
        self._using_piper = False
        if self.effect is not None:
            self.effect.stop()
        if self.engine is not None:
            self.engine.stop()
        self._cancel_process()
        self._cleanup()
        self._set_busy(False)
