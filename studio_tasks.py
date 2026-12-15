"""Long tasks (QGIS's task manager) in the theme's look.

QGIS lists running tasks in a popup over the status bar's task bar: a
narrow block bar pushed to the right of a table, with the share done apart
from it. While the plugin runs that popup shows our list instead, and the
same list is a panel of its own, Tasks (View > Panels), to dock anywhere.

Each task is a card across the whole width: its description, under it
the theme's progress bar, then its state, time, where it came from (when
that is known, see _Origins) and share done, and a button to cancel it
when it can be. Once the panel is open, the status bar's task bar brings
it forward instead of opening the popup; the popup's Show as Panel opens
it. While a Studio theme is shown the popup is one raised surface, like a
menu (QWidget#studioTaskPopup in style.qss); QGIS's list, frame and look
come back on unload.
"""
from qgis.core import QgsApplication, QgsProcessingAlgorithm, QgsTask
from qgis.gui import QgsDockWidget
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QAction, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout,
    QWidget,
)

from .studio_i18n import tr as _translate


def tr(text):
    """`text` in QGIS's language (studio_i18n, context "tasks")."""
    return _translate(text, "tasks")


# The panel's objectName: QGIS keeps where it is docked by it.
DOCK_NAME = "StudioTasksDock"
# The popup's objectName while it is ours and a Studio theme is shown.
POPUP_NAME = "studioTaskPopup"
POPUP_CLASS = "QgsTaskManagerFloatingWidget"
QGIS_LIST_CLASS = "QgsTaskManagerWidget"
CANCEL_ICON = "mTaskCancel.svg"
# The bar's steps: smooth at any width.
BAR_STEPS = 1000
# How often running times are brought up to date, ms.
TICK = 1000
# How long after QGIS has started its commands are followed (_Origins):
# finding them takes ~40 ms, kept out of the startup.
HOOK_DELAY = 2000
# While a command's modal dialog is open, how often it is checked for.
MODAL_CHECK = 250
Status = QgsTask.TaskStatus
FINISHED = (Status.Complete, Status.Terminated)
# Tasks QGIS keeps out of its own list (QGIS 3.26 and later).
HIDDEN = getattr(QgsTask.Flag, "Hidden", None)


def _state(status):
    return {
        Status.Queued: tr("Waiting"),
        Status.OnHold: tr("On hold"),
        Status.Running: tr("Running"),
        Status.Complete: tr("Done"),
        Status.Terminated: tr("Stopped"),
    }.get(status, "")


def _duration(ms):
    """0:07, 12:30, 1:02:03."""
    seconds = max(0, int(ms // 1000))
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _listed(task):
    return task is not None and not (HIDDEN is not None and task.flags() & HIDDEN)


def _plugin_of(task):
    """The name of the Python plugin whose code `task` runs, or None: its
    class's module, or a QgsTask.fromFunction()'s function's."""
    function = getattr(task, "function", None)
    module = getattr(function, "__module__", None) or type(task).__module__ or ""
    root = module.split(".")[0]
    try:
        from qgis import utils  # pylint: disable=import-outside-toplevel
    except ImportError:
        return None
    if root not in utils.plugins:
        return None
    name = utils.pluginMetadata(root, "name")
    return root if not name or name.startswith("__error__") else name


def _algorithm_near(widget):
    """The id of the Processing algorithm whose form `widget` is in (the
    Run button), or None."""
    while widget is not None:
        algorithm = getattr(widget, "algorithm", None)
        if callable(algorithm):
            try:
                found = algorithm()
            except TypeError:
                found = None
            if isinstance(found, QgsProcessingAlgorithm):
                return found.id()
        widget = widget.parentWidget()
    return None


class _Origins(QObject):
    """Where each task came from, read the moment it is added, for the
    cards (origin(key)); "" when nothing tells.

    - A command (QAction: menus, toolbars, the ribbon, shortcuts) whose
      handler added it, also on its modal dialog's OK, or triggered in the
      same turn of the event loop: the command's name. Our triggered slot
      runs after QGIS's, i.e. after the task was added: tasks added in this
      turn wait for it (`changed` tells the lists).
    - Else a Processing algorithm's form around the focused widget (its Run
      button): the algorithm's id, e.g. native:buffer.
    - Else a window other than QGIS's main one is active: its title.
    - And the Python plugin whose code the task runs, when it is one.

    Commands are followed through their triggered signal (no event filter:
    nothing runs on other events), those of the main window, found again
    after QGIS has started (plugins' commands then exist too)."""

    changed = pyqtSignal(int)

    def __init__(self, window):
        super().__init__()
        self._window = window
        self._manager = QgsApplication.taskManager()
        # key -> [what started it, Python plugin]
        self._origins = {}
        self._hooked = {}
        self._command = None
        # Tasks added in this turn of the event loop.
        self._pending = []
        self._unpend = QTimer(self)
        self._unpend.setSingleShot(True)
        self._unpend.setInterval(0)
        self._unpend.timeout.connect(self._pending.clear)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._settle_command)
        # Connected before any list's: the origin is known when it adds
        # the card.
        self._manager.taskAdded.connect(self._added)
        self._manager.taskAboutToBeDeleted.connect(self._gone)
        QTimer.singleShot(HOOK_DELAY, self.hook_commands)

    def origin(self, key):
        return " · ".join(part for part in self._origins.get(key, ()) if part)

    def hook_commands(self):
        """Follow the main window's commands not followed yet."""
        if self._window is None or sip.isdeleted(self._window):
            return
        for action in self._window.findChildren(QAction):
            address = sip.unwrapinstance(action)
            if address not in self._hooked:
                action.triggered.connect(self._triggered)
                self._hooked[address] = action

    def _triggered(self, *_args):
        action = self.sender()
        if isinstance(action, QAction):
            # Without & and … (Qt's own shortening for button labels).
            self._command = action.iconText() or action.toolTip() or None
            self._settle.start(0)
            for key in self._pending:
                parts = self._origins.get(key)
                if parts is not None and self._command:
                    parts[0] = self._command
                    self.changed.emit(key)
            self._pending.clear()

    def _settle_command(self):
        if QApplication.activeModalWidget() is not None:
            # The command's dialog: its OK may start the task.
            self._settle.start(MODAL_CHECK)
        else:
            self._command = None

    def _added(self, key):
        task = self._manager.task(key)
        if task is None:
            return
        label = self._command or _algorithm_near(QApplication.focusWidget())
        if not label:
            active = QApplication.activeWindow()
            if active is not None and active is not self._window:
                label = active.windowTitle().replace("[*]", "").strip()
        plugin = _plugin_of(task)
        self._origins[key] = [label, plugin if plugin != label else None]
        self._pending.append(key)
        self._unpend.start()

    def _gone(self, key):
        self._origins.pop(key, None)

    def detach(self):
        self._settle.stop()
        self._unpend.stop()
        for signal, slot in ((self._manager.taskAdded, self._added),
                             (self._manager.taskAboutToBeDeleted, self._gone)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        for action in self._hooked.values():
            if not sip.isdeleted(action):
                try:
                    action.triggered.disconnect(self._triggered)
                except (TypeError, RuntimeError):
                    pass
        self._hooked = {}
        self._window = None


class _Elided(QLabel):
    """One line of text cut with … to its width (the whole text in its
    tooltip): it never makes the panel wider."""

    def __init__(self, name):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._full = ""

    def set_full(self, text):
        if text != self._full:
            self._full = text
            self.setToolTip(text)
            self._elide()

    def resizeEvent(self, event):  # pylint: disable=invalid-name
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):  # pylint: disable=invalid-name
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._elide()

    def _elide(self):
        width = self.width() - self.contentsMargins().left() - self.contentsMargins().right()
        text = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, width))
        if text != self.text():
            self.setText(text)


class _Card(QFrame):
    """One task: its description and bar across the whole width, its state,
    time and share done under them, and Cancel when it can be."""

    def __init__(self, task, icon, origin):
        super().__init__()
        self.setObjectName("studioTask")
        self.task = task
        # () -> where the task came from, "" when not known.
        self._origin = origin
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 4)
        layout.setSpacing(5)
        self._text = _Elided("studioTaskText")
        layout.addWidget(self._text)
        # The theme's own bar (its blocks, its height); the share is
        # written below it, so the bar's text is off.
        self._bar = QProgressBar()
        self._bar.setObjectName("studioTaskBar")
        self._bar.setTextVisible(False)
        self._bar.setRange(0, BAR_STEPS)
        layout.addWidget(self._bar)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self._state = _Elided("studioTaskState")
        row.addWidget(self._state, 1)
        self._share = QLabel()
        self._share.setObjectName("studioTaskShare")
        row.addWidget(self._share)
        self._cancel = QToolButton()
        self._cancel.setObjectName("studioTaskCancel")
        self._cancel.setAutoRaise(True)
        self._cancel.setToolTip(tr("Cancel this task"))
        self._cancel.clicked.connect(self._cancel_task)
        # Cards are one height, and the shares in one column, with the
        # button or without.
        policy = self._cancel.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self._cancel.setSizePolicy(policy)
        row.addWidget(self._cancel)
        layout.addLayout(row)
        self.set_icon(icon)
        self.refresh()

    def set_icon(self, icon):
        self._cancel.setIcon(icon)
        self._cancel.setText("" if not icon.isNull() else "×")

    def _cancel_task(self):
        if not sip.isdeleted(self.task):
            self._cancel.setEnabled(False)
            self.task.cancel()

    def refresh(self):
        task = self.task
        if sip.isdeleted(task):
            return
        status = task.status()
        progress = max(0.0, min(100.0, task.progress()))
        self._text.set_full(task.description())
        self._bar.setValue(round(progress * BAR_STEPS / 100))
        state = _state(status)
        elapsed = task.elapsedTime() if status == Status.Running and hasattr(task, "elapsedTime") else -1
        if elapsed >= 0:
            state = f"{state} · {_duration(elapsed)}"
        origin = self._origin()
        if origin and origin != task.description():
            state = f"{state} · {origin}"
        self._state.set_full(state)
        self._share.setText(tr("{share}%").format(share=round(progress)))
        self._cancel.setVisible(task.canCancel() and status not in FINISHED)


class TaskList(QWidget):
    """Every task QGIS's task manager runs, one card each, in its order;
    `origins` (_Origins) tells where each came from.
    `on_pin`, if given, adds a header with Show as Panel calling it (the
    popup's list)."""

    def __init__(self, icon_for, origins, on_pin=None):
        super().__init__()
        self.setObjectName("studioTaskList")
        self._icon_for = icon_for
        self._origin_of = origins.origin
        self._manager = QgsApplication.taskManager()
        self._cards = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        if on_pin is not None:
            header = QWidget()
            header.setObjectName("studioTaskHeader")
            row = QHBoxLayout(header)
            row.setContentsMargins(10, 6, 6, 6)
            title = QLabel(tr("Tasks"))
            title.setObjectName("studioTaskTitle")
            row.addWidget(title, 1)
            pin = QToolButton()
            pin.setObjectName("studioTaskPin")
            pin.setAutoRaise(True)
            pin.setText(tr("Show as Panel"))
            pin.setToolTip(tr("Keep the tasks in a panel of their own (View > Panels > Tasks)"))
            pin.clicked.connect(on_pin)
            row.addWidget(pin)
            layout.addWidget(header)
        scroll = QScrollArea()
        scroll.setObjectName("studioTaskScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Without a Studio theme, the list's own surface (QGIS's popup is
        # translucent); a Studio theme's stylesheet paints it instead.
        scroll.viewport().setBackgroundRole(QPalette.ColorRole.Base)
        scroll.viewport().setAutoFillBackground(True)
        cards = QWidget()
        cards.setObjectName("studioTaskCards")
        self._column = QVBoxLayout(cards)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        self._empty = QLabel(tr("No tasks are running."))
        self._empty.setObjectName("studioTaskEmpty")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setWordWrap(True)
        self._column.addWidget(self._empty)
        self._column.addStretch(1)
        scroll.setWidget(cards)
        layout.addWidget(scroll, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK)
        self._timer.timeout.connect(self._tick)
        self._hooks = [
            (self._manager.taskAdded, self._added),
            (self._manager.taskAboutToBeDeleted, self._removed),
            (self._manager.progressChanged, self._changed),
            (self._manager.statusChanged, self._changed),
            (origins.changed, self._changed),
        ]
        for signal, slot in self._hooks:
            signal.connect(slot)
        for task in self._manager.tasks():
            self._add(task)
        self._update_empty()

    def detach(self):
        """Stop following the task manager (before the list is deleted)."""
        self._timer.stop()
        for signal, slot in self._hooks:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._hooks = []

    def restyle(self):
        """The cancel buttons' icon again (another theme or icon style)."""
        icon = self._icon_for(CANCEL_ICON)
        for card in self._cards.values():
            card.set_icon(icon)

    def _add(self, task):
        if not _listed(task) or task.status() in FINISHED:
            return
        key = self._manager.taskId(task)
        if key in self._cards or key < 0:
            return
        card = _Card(task, self._icon_for(CANCEL_ICON), lambda: self._origin_of(key))
        self._cards[key] = card
        self._column.insertWidget(self._column.count() - 2, card)
        self._update_empty()

    def _drop(self, key):
        card = self._cards.pop(key, None)
        if card is not None:
            self._column.removeWidget(card)
            card.hide()
            card.deleteLater()
            self._update_empty()

    def _added(self, key):
        self._add(self._manager.task(key))

    def _removed(self, key):
        self._drop(key)

    def _changed(self, key, *_args):
        card = self._cards.get(key)
        if card is None:
            return
        if sip.isdeleted(card.task) or card.task.status() in FINISHED:
            self._drop(key)
        else:
            card.refresh()

    def _tick(self):
        for key in list(self._cards):
            self._changed(key)

    def _update_empty(self):
        self._empty.setVisible(not self._cards)
        if self._cards and self.isVisible():
            self._timer.start()
        elif not self._cards:
            self._timer.stop()

    def showEvent(self, event):  # pylint: disable=invalid-name
        super().showEvent(event)
        self._tick()
        self._update_empty()

    def hideEvent(self, event):  # pylint: disable=invalid-name
        super().hideEvent(event)
        self._timer.stop()


class TaskPanel(QObject):
    """The Tasks panel and QGIS's task popup, both with a TaskList (see the
    module docstring). attach() in initGui, detach() in unload; restyle()
    when the theme or icon style changes."""

    def __init__(self, iface, icons):
        super().__init__()
        self._iface = iface
        self._icons = icons
        self._dock = None
        self._dock_list = None
        self._origins = None
        self._popup = None
        self._popup_list = None
        self._theirs = []
        # The popup's own objectName, stylesheet and margins, given back.
        self._popup_was = None
        self._studio = False

    def _icon(self, name):
        icon = self._icons.themed_icon(name)
        return icon if icon is not None else QgsApplication.getThemeIcon("/" + name)

    def attach(self):
        window = self._iface.mainWindow()
        if self._origins is None:
            self._origins = _Origins(window)
            # Plugins' commands exist once QGIS has started.
            self._iface.initializationCompleted.connect(self._hook_later)
        if self._dock is None:
            self._dock = QgsDockWidget(tr("Tasks"), window)
            self._dock.setObjectName(DOCK_NAME)
            self._dock_list = TaskList(self._icon, self._origins)
            self._dock.setWidget(self._dock_list)
            self._iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._dock)
            # Shown from View > Panels; at startup QGIS then puts it back
            # where it was left, open or not.
            self._dock.hide()
        if self._popup is None:
            self._take_popup(window)

    def _take_popup(self, window):
        popup = next((w for w in window.findChildren(QWidget) if w.metaObject().className() == POPUP_CLASS), None)
        if popup is None or popup.layout() is None:
            return
        self._popup = popup
        self._theirs = [
            w for w in popup.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if w.metaObject().className() == QGIS_LIST_CLASS
        ]
        for widget in self._theirs:
            widget.hide()
        self._popup_list = TaskList(self._icon, self._origins, on_pin=self._pin)
        popup.layout().addWidget(self._popup_list)
        popup.installEventFilter(self)
        popup.destroyed.connect(self._popup_gone)
        self._dress_popup()

    def _hook_later(self):
        QTimer.singleShot(HOOK_DELAY, self._origins.hook_commands)

    def _popup_gone(self, *_args):
        self._popup = self._popup_list = self._popup_was = None
        self._theirs = []

    def restyle(self, studio):
        """`studio`: a Studio theme is shown (the popup in its look)."""
        self._studio = studio
        for task_list in (self._dock_list, self._popup_list):
            if task_list is not None and not sip.isdeleted(task_list):
                task_list.restyle()
        self._dress_popup()

    def _dress_popup(self):
        popup = self._popup
        if popup is None or sip.isdeleted(popup):
            return
        if self._studio and self._popup_was is None:
            margins = popup.layout().contentsMargins()
            self._popup_was = (
                popup.objectName(), popup.styleSheet(),
                (margins.left(), margins.top(), margins.right(), margins.bottom()),
                popup.testAttribute(Qt.WidgetAttribute.WA_StyledBackground),
            )
            # QGIS's own translucent frame would stay over the theme's.
            popup.setObjectName(POPUP_NAME)
            popup.setStyleSheet("")
            popup.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            popup.layout().setContentsMargins(1, 1, 1, 1)
        elif not self._studio and self._popup_was is not None:
            name, sheet, margins, styled = self._popup_was
            self._popup_was = None
            popup.setObjectName(name)
            popup.setStyleSheet(sheet)
            popup.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, styled)
            popup.layout().setContentsMargins(*margins)

    def _pin(self):
        if self._popup is not None and not sip.isdeleted(self._popup):
            self._popup.hide()
        if self._dock is not None:
            self._dock.setUserVisible(True)

    def _panel_open(self):
        return self._dock is not None and self._dock.toggleViewAction().isChecked()

    def eventFilter(self, watched, event):  # pylint: disable=invalid-name
        # The panel is open: the status bar's task bar brings it forward
        # (its tab, when it shares a place) instead of the popup.
        if watched is self._popup and event.type() == QEvent.Type.Show and self._panel_open():
            QTimer.singleShot(0, self._pin)
        return False

    def detach(self):
        popup = self._popup
        if popup is not None and not sip.isdeleted(popup):
            popup.removeEventFilter(self)
            try:
                popup.destroyed.disconnect(self._popup_gone)
            except (TypeError, RuntimeError):
                pass
            self._studio = False
            self._dress_popup()
            if self._popup_list is not None:
                self._popup_list.detach()
                popup.layout().removeWidget(self._popup_list)
                # Gone at once, not at the next deferred delete: a reloaded
                # plugin must not find it.
                self._popup_list.hide()
                self._popup_list.setParent(None)
                self._popup_list.deleteLater()
            for widget in self._theirs:
                if not sip.isdeleted(widget):
                    widget.show()
        self._popup = self._popup_list = self._popup_was = None
        self._theirs = []
        if self._dock is not None:
            self._dock_list.detach()
            self._iface.removeDockWidget(self._dock)
            self._dock.hide()
            self._dock.setParent(None)
            self._dock.deleteLater()
            self._dock = self._dock_list = None
        if self._origins is not None:
            try:
                self._iface.initializationCompleted.disconnect(self._hook_later)
            except (TypeError, RuntimeError):
                pass
            self._origins.detach()
            self._origins = None
