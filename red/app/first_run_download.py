"""The first-run wizard's download page: what it fetches and how it shows progress."""

from __future__ import annotations

import sys
from PySide6.QtCore import QProcess
from PySide6.QtCore import QProcessEnvironment
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtWidgets import QProgressBar
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWizardPage
from .pages import _hint


class DownloadPage(QWizardPage):
    """Runs `red setup` (the models: language model, speech, voice, wake word), then the tier benchmark
    (`red bench --apply`, red/bench.py: about 20 s, writes the tier and its model), and shows their output.
    A custom `command` (the tests) runs alone unless a `bench_command` is given too."""

    def __init__(self, settings, command=None, bench_command=None, env_provider=None):
        super().__init__()
        self.settings = settings
        self.env_provider = env_provider or (lambda: {})     # the models picked on the Brain and ears page
        self.setTitle("Download Perch's brain and voice")
        if command is None:
            command = [sys.executable, "-m", "red", "--home", str(settings.home), "setup"]
            bench_command = bench_command or [sys.executable, "-m", "red.bench", "--apply"]
        self.command = command
        self.steps = [command] + ([bench_command] if bench_command else [])
        self.step = 0
        self.tier_line = ""
        self.busy = False
        self.process: QProcess | None = None
        self.finished_ok = False
        layout = QVBoxLayout(self)
        layout.addWidget(_hint("Perch downloads its language model, speech recognition, voice and wake word once: "
                               "about 3.5 to 6 GB depending on your PC, checked against known checksums. "
                               "It can stop and resume. You can also do it later from the settings."))
        self.button = QPushButton("Download now")
        self.button.clicked.connect(self.start)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1)
        layout.addWidget(self.bar)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        layout.addWidget(self.log)
        self.status = _hint("")
        layout.addWidget(self.status)

    def running(self) -> bool:
        """True from Download until the last step is done (setup, then the speed test)."""
        return self.busy or (self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning)

    def start(self) -> None:
        if self.running():
            return
        self.log.clear()
        self.finished_ok = False
        self.step = 0
        self.tier_line = ""
        self.busy = True
        self.button.setEnabled(False)
        self._run_step()

    def _run_step(self) -> None:
        command = self.steps[self.step]
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("RED_HOME", str(self.settings.home))
        for key, value in self.env_provider().items():       # setup fetches the picked models
            env.insert(key, value)
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._step_done)
        self.process.errorOccurred.connect(lambda *_: self._step_done(-1, None))
        self.bar.setRange(0, 0)
        self.status.setText("Downloading…" if self.step == 0 else "Testing how fast this PC is (about 20 s)…")
        self.process.start(command[0], command[1:])

    def _step_done(self, code, _status) -> None:
        if self.process is not None and self.process.property("handled"):
            return                                   # finished and errorOccurred can both come
        if self.process is not None:
            self.process.setProperty("handled", True)
        if code == 0 and self.step + 1 < len(self.steps):
            self.step += 1
            self._run_step()
            return
        if self.step > 0 and code != 0:
            # The downloads worked; only the speed test didn't. Perch starts with the hardware's pick.
            self.tier_line = "The speed test didn't finish; Perch uses the model picked for your hardware."
            code = 0
        self._done(code, _status)

    def _read(self) -> None:
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in text.replace("\r", "\n").splitlines():
            if line.strip():
                self.log.appendPlainText(line.rstrip())
                if line.startswith("Tier: "):
                    self.tier_line = line.strip()

    def _done(self, code, _status) -> None:
        self.busy = False
        self.bar.setRange(0, 1)
        self.bar.setValue(1 if code == 0 else 0)
        self.finished_ok = code == 0
        self.button.setEnabled(True)
        self.button.setText("Download again" if code == 0 else "Try again")
        self.status.setText(" ".join(filter(None, ["Everything Perch needs is here.", self.tier_line])) if code == 0 else
                            "That didn't finish. You can try again, or carry on and do it later from the settings.")
        self.completeChanged.emit()

    def cleanupPage(self):  # noqa: N802
        pass
