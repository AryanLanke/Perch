"""A2h step 1: let go of the GPU and Milo's servers before Windows shuts down. Fake runner only: never a
real shutdown."""

import threading

import pytest

from red import power
from red.tools.system import CancelShutdown, Restart, Shutdown
from fakes import FakeRunner
from test_voice_app import world  # noqa: F401 (fixture)


@pytest.fixture(autouse=True)
def _clean():
    power.let_go = None
    power.disarm()
    yield
    power.let_go = None
    power.disarm()


def shutdown_args(runner):
    return [f for f in runner.flags if f[0] in ("/s", "/r")]


def test_without_the_voice_loop_now_is_still_now():
    runner = FakeRunner()
    tool = Shutdown(runner=runner)
    assert tool.run(minutes=0) == "Shutting down now."
    assert shutdown_args(runner)[-1][-2:] == ["/t", "0"]
    assert tool.take_later() is None


def test_now_gives_red_a_few_seconds_and_lets_go_after_speaking():
    released = []
    power.let_go = lambda: released.append("gone")
    runner = FakeRunner()
    tool = Shutdown(runner=runner)
    assert tool.run(minutes=0) == "Shutting down now."
    assert shutdown_args(runner)[-1][-2:] == ["/t", str(power.GRACE_SECONDS)]
    assert released == []                            # not before the reply is spoken
    tool.take_later()()                              # the Executor runs it after speaking
    assert released == ["gone"]


def test_a_restart_lets_go_too():
    released = []
    power.let_go = lambda: released.append("gone")
    tool = Restart(runner=FakeRunner())
    tool.run(minutes=0)
    tool.take_later()()
    assert released == ["gone"]


def test_a_shutdown_set_for_later_arms_a_timer_that_cancel_disarms():
    power.let_go = lambda: None
    runner = FakeRunner()
    Shutdown(runner=runner).run(minutes=60)
    assert shutdown_args(runner)[-1][-2:] == ["/t", "3600"]
    assert power.armed()
    CancelShutdown(runner=runner).run()
    assert not power.armed()


def test_the_timer_lets_go_lead_seconds_before(monkeypatch):
    fired = threading.Event()
    power.let_go = fired.set
    monkeypatch.setattr(power, "LEAD_SECONDS", 3599.9)
    power.arm(3600, "shutdown")
    assert fired.wait(2.0)


def test_a_failing_let_go_never_stops_the_shutdown(caplog):
    def boom():
        raise RuntimeError("driver busy")
    power.let_go = boom
    power.release("shutdown")                        # no exception
    assert "Couldn't let go" in caplog.text


def test_a_new_schedule_replaces_the_old_timer():
    power.let_go = lambda: None
    runner = FakeRunner()
    Shutdown(runner=runner).run(minutes=60)
    first = power._timer
    Shutdown(runner=runner).run(minutes=30)
    assert power._timer is not first and not first.is_alive()


def test_the_voice_loop_lets_go_of_the_model_and_the_ears(world):
    from test_voice_app import make_app
    app, *_ = make_app(world)
    unloaded = []
    app.router.llm.unload = lambda: unloaded.append(True)
    freed = []
    app.free_ears = lambda: freed.append(True) or True
    app.let_go()
    assert unloaded == [True] and freed == [True]
