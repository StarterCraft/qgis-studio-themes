"""Keeps QGIS 4's welcome screen hidden.

QGIS 4 lays a dark QML page (QgsWelcomeScreen, a QQuickWidget with no
objectName, a child of the main window's central widget) over the map
canvas: news, recent projects, templates. QGIS has no setting for it
(proj-open-at-launch "new project" still shows it), shows it again with
QgsWelcomeScreen::showScene() (startup, a project closed), and keeps a
pointer to it, so it must not be deleted.

The plugin finds it by class name and keeps it hidden: a Show event is
answered with hide() on the next turn of the event loop (not during the
show: Qt is still mapping it). Its geometry is never touched: showScene()
takes the widget's size once, at its first show, as the most it will ever
be (mOriginalWidth / mOriginalHeight in refreshGeometry), so shrinking it
then would leave it 0 x 0 for good once the setting is switched off.
Recent projects stay in Project > Open Recent (and the ribbon's list).
"""

from qgis.core import QgsSettings
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QEvent, QObject, QTimer
from qgis.PyQt.QtWidgets import QWidget

SETTING = "studio_themes/hideWelcomeScreen"
CLASS_NAME = "QgsWelcomeScreen"


def enabled():
    return QgsSettings().value(SETTING, True, type=bool)


def set_enabled(value):
    QgsSettings().setValue(SETTING, bool(value))


def _is_welcome(obj):
    return isinstance(obj, QWidget) and obj.metaObject().className() == CLASS_NAME


class WelcomeScreenBlocker(QObject):
    """attach(main window) while hiding is wanted, detach() to give the
    welcome screen back to QGIS (it is not shown again until QGIS asks)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._screens = []
        self._watched = None

    def attach(self, window):
        """Hide the welcome screens there are and catch one created later
        (QGIS may build it after the plugins load)."""
        if window is None:
            return
        central = window.centralWidget()
        if central is not None and central is not self._watched:
            self._unwatch()
            central.installEventFilter(self)
            self._watched = central
        for widget in window.findChildren(QWidget):
            if _is_welcome(widget):
                self._take(widget)

    def detach(self):
        self._unwatch()
        for widget in self._screens:
            if not sip.isdeleted(widget):
                widget.removeEventFilter(self)
        self._screens = []

    def _unwatch(self):
        if self._watched is not None and not sip.isdeleted(self._watched):
            self._watched.removeEventFilter(self)
        self._watched = None

    def _take(self, widget):
        if widget in self._screens:
            return
        self._screens.append(widget)
        widget.installEventFilter(self)
        widget.destroyed.connect(lambda *_args, w=widget: self._forget(w))
        # Possibly in the middle of its show (ChildPolished): hidden later.
        QTimer.singleShot(0, lambda w=widget: self._hide(w))

    def _forget(self, widget):
        self._screens = [w for w in self._screens if w is not widget]

    def eventFilter(self, obj, event):  # pylint: disable=invalid-name
        kind = event.type()
        if kind == QEvent.Type.Show and obj in self._screens:
            # Not during its own show: Qt is still mapping it.
            QTimer.singleShot(0, lambda w=obj: self._hide(w))
        elif kind == QEvent.Type.ChildPolished and obj is self._watched:
            # Not ChildAdded: then the child is still being constructed and
            # does not have its class name yet.
            child = event.child()
            if _is_welcome(child):
                self._take(child)
        return False

    def _hide(self, widget):
        if widget in self._screens and not sip.isdeleted(widget) and widget.isVisible():
            widget.hide()
