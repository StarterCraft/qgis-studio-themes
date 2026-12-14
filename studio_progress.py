"""The plugin's long work in QGIS's own task progress bar (the status bar).

Two kinds:

- busy(): work in the GUI thread (a theme built and applied, the icon style
  changed, the super ribbon's pages built). Nothing else paints meanwhile,
  so whoever works moves the bar with step().
- background(): a worker thread's job (the icon masks drawn), during which
  QGIS stays usable.

With more than one task running QGIS's bar shows only that it is busy, no
share.
"""
import contextlib
import threading
import time

from qgis.core import QgsApplication, QgsProxyProgressTask, QgsTask
from qgis.PyQt.QtCore import QEventLoop
from qgis.PyQt.QtWidgets import QApplication

# Seconds busy() waits at most for the task to run: QGIS's bar takes a
# share only from a running one (all of its threads may be taken).
START_WAIT = 0.05


class _JobTask(QgsTask):
    """Stands for a worker thread's job in QGIS's task manager: waits until
    end(). Silent (no system notification when it is done), and QGIS quits
    without asking about it."""

    def __init__(self, text):
        super().__init__(text, QgsTask.Flag.CancelWithoutPrompt | QgsTask.Flag.Silent)
        self._ended = threading.Event()

    def run(self):
        self._ended.wait()
        return True

    def cancel(self):
        self._ended.set()
        super().cancel()

    def show(self, done):
        """The share done, 0..1 (GUI thread)."""
        if not self._ended.is_set():
            self.setProgress(100 * done)

    def end(self):
        self._ended.set()


class StatusProgress:
    """See the module docstring. GUI thread only."""

    def __init__(self, iface):
        self._iface = iface
        self._task = None
        # The part of the bar the present work fills (part), and how far
        # the bar is: it never moves back.
        self._span = (0.0, 1.0)
        self._reached = 0.0

    @contextlib.contextmanager
    def busy(self, text):
        """The bar while the block runs (it may only flash when the work is
        quick). Nested blocks share the outer one. Pending events are
        processed first (not the user's), so the block starts from a state
        they may have changed; nested, and while QGIS starts (its window not
        shown yet), none are."""
        window = self._iface.mainWindow()
        if self._task is not None or window is None or not window.isVisible():
            yield
            return
        task = QgsProxyProgressTask(text)
        QgsApplication.taskManager().addTask(task)
        self._task = task
        self._span, self._reached = (0.0, 1.0), 0.0
        try:
            end = time.monotonic() + START_WAIT
            while task.status() == QgsTask.TaskStatus.Queued and time.monotonic() < end:
                time.sleep(0.001)
            self.step(0)
            yield
        finally:
            self._task = None
            task.finalize(True)

    @contextlib.contextmanager
    def part(self, start, end):
        """The block's steps 0..1 fill the bar from `start` to `end` (shares
        of the part around it)."""
        outer = self._span
        low, high = outer
        self._span = (low + (high - low) * start, low + (high - low) * end)
        try:
            yield
        finally:
            self._span = outer

    def step(self, done, events=True):
        """Move the bar to `done` (0..1). With `events` QGIS also handles
        what is pending (not the user's input); without, only the bar is
        painted: for work that must not be entered again half way."""
        if self._task is None:
            return
        low, high = self._span
        self._reached = max(self._reached, low + (high - low) * done)
        # The bar paints itself at once.
        self._task.setProxyProgress(100 * self._reached)
        if events:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    @staticmethod
    def background(text):
        """The bar for a worker thread's job: the task's show(share) moves
        it, its end() must be called whatever becomes of the job."""
        task = _JobTask(text)
        QgsApplication.taskManager().addTask(task)
        return task
