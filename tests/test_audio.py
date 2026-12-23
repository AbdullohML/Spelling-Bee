"""Audio service behavior without requiring classroom audio hardware."""

import os
import wave
from pathlib import Path
import pytest
from PySide6.QtCore import QObject, QTimer, Signal

from PySide6.QtCore import QProcess
from PySide6.QtMultimedia import QSoundEffect
from PySide6.QtTextToSpeech import QTextToSpeech

from spelling_bee.audio import PIPER_VOICE, Speaker, resolve_override, store_override, valid_pcm_wave
from spelling_bee.audio_probe import main as probe_main


class FakeEffect(QObject):
    statusChanged = Signal()
    playingChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = None
        self.play_count = 0
        self.stopped = False

    def setSource(self, source):
        self.source = source

    def play(self):
        self.play_count += 1

    def stop(self):
        self.stopped = True

    def status(self):
        return QSoundEffect.Status.Ready

    def isPlaying(self):
        return False


class FakeEngine(QObject):
    errorOccurred = Signal(object, str)
    stateChanged = Signal(object)

    def __init__(self):
        super().__init__()
        self.rate = None
        self.words = []
        self.stopped = False

    def setRate(self, rate):
        self.rate = rate

    def setVolume(self, volume):
        pass

    def say(self, word):
        self.words.append(word)

    def stop(self):
        self.stopped = True


def make_wave(path: Path, frames: int = 800) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\0\0" * frames)


def test_pcm_wave_validation(tmp_path):
    good = tmp_path / "good.wav"
    make_wave(good)
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not wav")
    empty = tmp_path / "empty.wav"
    make_wave(empty, 0)
    assert valid_pcm_wave(good)
    assert not valid_pcm_wave(bad)
    assert not valid_pcm_wave(empty)


def test_override_is_copied_to_profile_with_safe_key(tmp_path):
    source = tmp_path / "teacher recording.wav"
    make_wave(source)
    profile = tmp_path / "profile"
    key = store_override(source, profile)
    assert key.startswith("audio/") and Path(key).name.endswith(".wav")
    assert resolve_override(profile, key).read_bytes() == source.read_bytes()
    assert source.exists()
    for invalid in ("../escape.wav", "audio/../escape.wav", "audio\\..\\escape.wav"):
        with pytest.raises(ValueError):
            resolve_override(profile, invalid)


def test_no_engine_or_fallback_reports_error(qtbot, tmp_path):
    speaker = Speaker(data_root=tmp_path, espeak=tmp_path / "missing.exe", use_native=False)
    errors = []
    speaker.error.connect(errors.append)
    speaker.play("arbitraryword")
    assert errors and "No offline" in errors[-1]
    assert not speaker.is_busy


def test_invalid_override_falls_back_without_blocking(qtbot, tmp_path):
    bad = tmp_path / "bad.wav"
    bad.write_text("bad", encoding="utf-8")
    speaker = Speaker(data_root=tmp_path, espeak=tmp_path / "missing", use_native=False)
    errors = []
    speaker.error.connect(errors.append)
    speaker.play("word", bad)
    assert any("valid PCM" in message for message in errors)
    assert not speaker.is_busy


def test_stop_cancels_process_and_clears_busy(qtbot, tmp_path):
    fake = tmp_path / "fake.exe"
    fake.touch()
    speaker = Speaker(data_root=tmp_path, espeak=fake, use_native=False)
    speaker._start_process = lambda *_args: None
    killed = []
    speaker.play("word")
    assert speaker.is_busy
    speaker.process.state = lambda: QProcess.ProcessState.Running
    speaker.process.kill = lambda: killed.append(True)
    speaker.stop()
    assert killed and not speaker.is_busy


def test_probe_requires_explicit_self_test():
    with pytest.raises(SystemExit):
        probe_main([])


def test_replay_generation_changes_and_stop_is_safe(qtbot, tmp_path):
    speaker = Speaker(data_root=tmp_path, espeak=None, use_native=False)
    generation = speaker._generation
    speaker.play("word")
    assert speaker._generation > generation
    speaker.stop()
    assert not speaker.is_busy


def test_native_voice_speed_and_error_falls_back(qtbot, tmp_path):
    fallback = tmp_path / "espeak-ng"
    fallback.touch()
    engine = FakeEngine()
    speaker = Speaker(data_root=tmp_path, engine=engine, espeak=fallback)
    speaker._synthesize = lambda text, rate: setattr(speaker, "fallback_request", (text, rate))
    speaker.play("newword", rate=2.0)
    assert engine.words == ["newword"] and engine.rate == 0.25
    engine.errorOccurred.emit(QTextToSpeech.ErrorReason.Configuration, "unavailable")
    assert engine.stopped and speaker.fallback_request == ("newword", 2.0)
    speaker.stop()


def test_saved_default_rate_is_used_when_play_has_no_override(qtbot, tmp_path):
    engine = FakeEngine()
    speaker = Speaker(data_root=tmp_path, engine=engine, use_native=False, rate=0.18)
    speaker.play("word")
    assert engine.rate == 0.18
    speaker.stop()


def test_native_completion_clears_busy(qtbot, tmp_path):
    engine = FakeEngine()
    speaker = Speaker(data_root=tmp_path, engine=engine, use_native=False)
    completed = []
    speaker.finished.connect(lambda: completed.append(True))
    speaker._busy = True
    speaker._using_native = True
    engine.stateChanged.emit(QTextToSpeech.State.Ready)
    assert not speaker.is_busy and completed == [True]


def test_wav_override_takes_precedence(qtbot, tmp_path):
    wav_path = tmp_path / "override.wav"
    make_wave(wav_path)
    effect = FakeEffect
    speaker = Speaker(data_root=tmp_path, engine=FakeEngine(), espeak=None, effect_factory=effect)
    speaker.play("ignored", wav_path, rate=0.2)
    assert Path(speaker.effect.source.toLocalFile()) == wav_path.resolve()
    assert speaker.effect.play_count == 1
    assert not speaker.engine.words
    speaker.stop()


def test_timeout_stops_playback_and_cleans_up(qtbot, tmp_path):
    wav_path = tmp_path / "override.wav"
    make_wave(wav_path)
    speaker = Speaker(data_root=tmp_path, engine=FakeEngine(), use_native=False, effect_factory=FakeEffect)
    errors = []
    speaker.error.connect(errors.append)
    speaker.play("", wav_path)
    speaker._timed_out()
    assert not speaker.is_busy and speaker.effect.stopped
    assert errors[-1] == "Pronunciation timed out"


def test_stale_process_completion_is_ignored(qtbot, tmp_path):
    speaker = Speaker(data_root=tmp_path, use_native=False, espeak=None, effect_factory=FakeEffect)
    speaker._process_finished(0, QProcess.ExitStatus.NormalExit)
    assert speaker.effect is None and not speaker.is_busy


def test_piper_is_preferred_for_auto_and_receives_speed_and_new_words(qtbot, tmp_path):
    executable = tmp_path / "piper"
    model = tmp_path / "voice.onnx"
    for file in (executable, model, Path(str(model) + ".json")):
        file.touch()
    engine = FakeEngine()
    speaker = Speaker(data_root=tmp_path, engine=engine, piper=executable, piper_model=model)
    requests = []
    speaker._start_process = lambda exe, args, text: requests.append((exe, args, text))
    speaker.play("unpredictable", rate=0.25)
    assert requests[0][0] == executable and requests[0][2] == "unpredictable"
    assert float(requests[0][1][requests[0][1].index("--length_scale") + 1]) == 0.8
    assert not engine.words
    assert speaker.set_voice(PIPER_VOICE)
    speaker.stop()


def test_piper_failure_falls_back_to_espeak(qtbot, tmp_path):
    executable = tmp_path / "piper"
    model = tmp_path / "voice.onnx"
    fallback = tmp_path / "espeak"
    for file in (executable, model, fallback, Path(str(model) + ".json")):
        file.touch()
    speaker = Speaker(data_root=tmp_path, use_native=False, espeak=fallback, piper=executable, piper_model=model)
    requests = []
    speaker._start_process = lambda exe, args, text: requests.append((exe, text))
    speaker.play("newword")
    speaker._process_finished(1, QProcess.ExitStatus.NormalExit)
    assert requests == [(executable, "newword"), (fallback, "newword")]
    speaker.stop()


def test_replay_waits_for_cancelled_process_and_keeps_latest_request(qtbot, tmp_path):
    speaker = Speaker(data_root=tmp_path, use_native=False)
    process = speaker.process
    state = [QProcess.ProcessState.Running]
    starts = []
    kills = []
    process.state = lambda: state[0]
    process.kill = lambda: kills.append(True)
    process.start = lambda executable, args: starts.append((executable, args))
    speaker._busy = True
    speaker._cancel_process()
    speaker._start_process(Path("first"), ["--first"], "first")
    speaker._start_process(Path("second"), ["--second"], "second")
    assert kills == [True] and not starts
    state[0] = QProcess.ProcessState.NotRunning
    speaker._process_finished(1, QProcess.ExitStatus.CrashExit)
    qtbot.waitUntil(lambda: bool(starts), timeout=1000)
    assert starts == [("second", ["--second"])]
    assert speaker._pending_text == "second"
    speaker.stop()


def test_failed_piper_start_defers_fallback_and_ignores_cancelled_request(qtbot, tmp_path):
    speaker = Speaker(data_root=tmp_path, use_native=False)
    requests = []
    speaker._synthesize = lambda text, rate: requests.append((text, rate))
    speaker._busy = True
    speaker._using_piper = True
    speaker._current_text = "unpredictable"
    speaker._current_rate = 0.1
    speaker._process_error(QProcess.ProcessError.FailedToStart)
    assert not requests
    qtbot.waitUntil(lambda: bool(requests), timeout=1000)
    assert requests == [("unpredictable", 0.1)]
    speaker._using_piper = True
    speaker._process_error(QProcess.ProcessError.FailedToStart)
    speaker.stop()
    timer = QTimer()
    timer.setSingleShot(True)
    with qtbot.waitSignal(timer.timeout, timeout=1000):
        timer.start(0)
    assert requests == [("unpredictable", 0.1)]


@pytest.mark.skipif(not os.environ.get("PIPER_TEST_DIRECTORY"), reason="No staged Piper runtime")
def test_real_piper_synthesizes_a_new_word_without_blocking(qtbot, tmp_path):
    runtime = Path(os.environ["PIPER_TEST_DIRECTORY"])
    executable = runtime / ("piper.exe" if os.name == "nt" else "piper")
    model = runtime / "en_US-ljspeech-high.onnx"
    speaker = Speaker(data_root=tmp_path, use_native=False, piper=executable,
                      piper_model=model, effect_factory=FakeEffect, timeout_ms=60000)
    errors = []
    speaker.error.connect(errors.append)
    speaker.play("unpredictable")
    assert speaker.is_busy
    qtbot.waitUntil(lambda: speaker.effect is not None or bool(errors), timeout=65000)
    assert not errors
    assert valid_pcm_wave(Path(speaker.effect.source.toLocalFile()))
    speaker.stop()


@pytest.mark.skipif(not os.environ.get("PIPER_TEST_DIRECTORY"), reason="No staged Piper runtime")
@pytest.mark.parametrize("_attempt", range(8))
def test_real_piper_replay_cancels_previous_process(qtbot, tmp_path, _attempt):
    runtime = Path(os.environ["PIPER_TEST_DIRECTORY"])
    executable = runtime / ("piper.exe" if os.name == "nt" else "piper")
    speaker = Speaker(data_root=tmp_path, use_native=False, piper=executable,
                      piper_model=runtime / "en_US-ljspeech-high.onnx",
                      effect_factory=FakeEffect, timeout_ms=60000)
    errors = []
    speaker.error.connect(errors.append)
    speaker.play("replacement")
    old_process = speaker.process
    speaker.play("unpredictable")
    assert speaker.process is old_process
    qtbot.waitUntil(lambda: speaker.effect is not None or bool(errors), timeout=65000)
    assert not errors
    assert valid_pcm_wave(Path(speaker.effect.source.toLocalFile()))
    speaker.stop()
