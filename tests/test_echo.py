"""Milo's own voice out of the wake check (red/echo.py, A2e2): no speakers, no microphone."""

import numpy as np
import pytest

from red import echo
from red.echo import EchoCheck, PlaybackTap, envelope, tap_speaker
from red.wakeword import VAD_CHUNK, HeyRedDetector

SR = 16_000


class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


class Player:
    def __init__(self):
        self.played, self.stops, self.waits = [], 0, 0

    def play(self, audio, samplerate):
        self.played.append((audio, samplerate))

    def wait(self):
        self.waits += 1

    def stop(self):
        self.stops += 1


def speech(seconds, seed=1):
    """Noise shaped like speech: syllables 4-6 a second, with pauses."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    shape = np.clip(np.sin(2 * np.pi * 2.3 * t) * np.sin(2 * np.pi * 0.7 * t + 1), 0, None)
    return (rng.standard_normal(t.size) * shape * 0.3).astype(np.float32)


def chunks_of(audio):
    return [audio[i:i + VAD_CHUNK] for i in range(0, audio.size - VAD_CHUNK + 1, VAD_CHUNK)]


def heard_through_room(far, delay, gain=0.15, noise=0.001, seed=2):
    rng = np.random.default_rng(seed)
    mic = np.concatenate([np.zeros(int(delay * SR), np.float32), far])[:far.size] * gain
    return mic + rng.normal(0, noise, mic.size).astype(np.float32)


def test_the_tap_plays_as_before_and_keeps_what_played_when():
    clock, player = Clock(), Player()
    tap = PlaybackTap(player, clock)
    audio = speech(1.0)
    tap.play(audio, SR)
    assert player.played[0][0] is audio
    tap.wait()
    assert player.waits == 1
    levels = tap.levels(100.0, 100.0 + 30 * echo.STEP_SECONDS)
    assert levels.size == 30
    assert np.allclose(levels, envelope(audio, SR)[:30], atol=1e-3)
    assert not tap.levels(98.0, 99.9).any() and not tap.levels(101.1, 102.0).any()


def test_stop_cuts_what_played_short():
    clock = Clock()
    tap = PlaybackTap(Player(), clock)
    tap.play(speech(2.0), SR)
    clock.t = 100.5
    tap.stop()
    assert tap.levels(100.0, 100.4).any() and not tap.levels(100.6, 102.0).any()


def test_old_playback_is_forgotten():
    clock = Clock()
    tap = PlaybackTap(Player(), clock)
    tap.play(speech(0.5), SR)
    clock.t += echo.KEEP_SECONDS + 5
    tap.play(speech(0.5), SR)
    assert len(tap._parts) == 1


def test_tap_speaker_wraps_the_player_and_the_piper_fallback_once():
    class Speaker:
        pass

    speaker, fallback, player = Speaker(), Speaker(), Player()
    speaker.player = fallback.player = player
    speaker.fallback = fallback
    tap = tap_speaker(speaker)
    assert speaker.player is tap and fallback.player is tap and tap.inner is player
    assert tap_speaker(speaker) is tap                      # not wrapped twice
    assert tap_speaker(object()) is None


def played_and_heard(delay=0.15, seconds=1.3, user=None):
    """Milo played `seconds` of speech at t=100; the mic heard it `delay` later (plus `user`)."""
    clock = Clock()
    tap = PlaybackTap(Player(), clock)
    far = speech(seconds + 1.0)
    tap.play(far, SR)
    mic = heard_through_room(far, delay)
    if user is not None:
        mic[int(0.5 * SR):int(0.5 * SR) + user.size] += user
    steps = int(seconds * SR) // VAD_CHUNK                # whole chunks, as the detector hands them over
    clip = mic[int(0.2 * SR):int(0.2 * SR) + steps * VAD_CHUNK]
    return tap, clip, 100.0 + 0.2 + steps * VAD_CHUNK / SR


def test_reds_own_voice_is_known_at_its_delay():
    tap, clip, end = played_and_heard(delay=0.15)
    verdict = EchoCheck(tap).check(chunks_of(clip), end)
    assert verdict.own and verdict.match > 0.95 and verdict.left_over < 0.02
    assert abs(verdict.delay - 0.15) <= 0.01


def test_a_user_talking_over_red_is_not_reds_voice():
    user = speech(0.6, seed=9) * 0.5
    tap, clip, end = played_and_heard(user=user)
    check = EchoCheck(tap)
    for _ in range(echo.LEARN_FROM):                     # the echo learned from Milo alone first
        t2, c2, e2 = played_and_heard()
        check.tap = t2
        assert check.check(chunks_of(c2), e2).own
    assert check.learned is not None and abs(check.learned[0] - 0.15) <= 0.01
    check.tap = tap
    verdict = check.check(chunks_of(clip), end)
    assert not verdict.own and verdict.left_over > echo.LEFT_OVER


def test_nothing_playing_is_never_reds_voice():
    tap = PlaybackTap(Player(), Clock())
    verdict = EchoCheck(tap).check(chunks_of(speech(1.0)), 100.0)
    assert not verdict.own and verdict.playing == 0


def test_a_clip_red_played_after_is_not_explained_by_it():
    # Milo started talking after the clip: its voice can't be in it.
    tap, clip, end = played_and_heard()
    verdict = EchoCheck(tap).check(chunks_of(clip), 99.0)
    assert not verdict.own


# --- the wake detector --------------------------------------------------------------------

class Vad:
    """Speech when the chunk is loud."""

    def __call__(self, chunk):
        return 0.9 if np.abs(chunk).max() > 0.02 else 0.0


def feed(detector, audio):
    for i in range(0, audio.size, 1280):
        detector.score(audio[i:i + 1280])


def burst():
    quiet = np.zeros(int(0.6 * SR), np.float32)
    return np.concatenate([quiet, speech(0.8, seed=4) + 0.05 * np.sign(speech(0.8, seed=4)), quiet])


@pytest.mark.parametrize("own", [True, False])
def test_the_detector_skips_whisper_for_reds_own_voice(own):
    heard, asked = [], []

    def check(chunks, ago):
        asked.append((len(chunks), ago))
        return echo.Verdict(own, 0.95, 0.01, 1.0, 0.15)

    det = HeyRedDetector(Vad(), lambda clip: heard.append(clip) or "Hey Milo")
    det.own_voice = check
    feed(det, burst())
    assert asked and asked[0][1] >= 0
    assert (len(heard), det.own_voice_skips) == ((0, 1) if own else (1, 0))


def test_a_failing_echo_check_never_deafens_the_wake_word():
    heard = []
    det = HeyRedDetector(Vad(), lambda clip: heard.append(clip) or "Hey Milo")

    def broken(chunks, ago):
        raise RuntimeError("no playback")

    det.own_voice = broken
    feed(det, burst())
    assert len(heard) == 1
