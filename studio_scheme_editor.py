"""Plugins > QGIS Studio Themes > Color Scheme…: the colours of the active
Studio theme, each a QgsColorButton with its name; the tooltip says what
it paints (studio_scheme.GROUPS). The window does not block QGIS (a
QMainWindow of its own), so the colours can be tried on the real
interface:

- Apply: QGIS shows the colours now, nothing is saved (the plugin's
  preview_scheme); "Preview while editing" applies each change once the
  edits rest.
- Save to Theme: the active theme keeps them (studio_scheme: the plugin's
  themes in schemes/<folder>.qss, one's own in its file).
- Save as New Theme…: a theme of one's own with these colours, switched to.
- Cancel (or closing the window): the theme as saved is shown again.

Main colours show by default, the rest under "All shades". Shades written
as plain colours follow the colours they were made from until set
themselves (studio_scheme.FOLLOWERS); a set colour has a reset button.
"""
from qgis.core import QgsApplication, QgsSettings
from qgis.gui import QgsColorButton
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QSize, Qt, QTimer
from qgis.PyQt.QtGui import QAction, QColor, QKeySequence
from qgis.PyQt.QtWidgets import (
    QApplication, QCheckBox, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget,
)

from . import studio_scheme
from .studio_i18n import tr
from .studio_tokens import format_color, parse_color

SHOW_ALL_SETTING = "studio_themes/schemeAllShades"
LIVE_SETTING = "studio_themes/schemeLivePreview"
# Edits rest this long before "Preview while editing" applies them (each
# preview restyles the whole of QGIS).
LIVE_DELAY = 700


def _t(text):
    """The window's texts in QGIS's language (studio_i18n, context "scheme")."""
    return tr(text, "scheme")


def _qcolor(value):
    r, g, b, a = parse_color(value)
    return QColor(round(r), round(g), round(b), round(a * 255))


def _value(color):
    return format_color((color.red(), color.green(), color.blue(), color.alphaF()))


def _action(parent, name, text, tip="", shortcut=None, checkable=False):
    action = QAction(text, parent)
    action.setObjectName(name)
    if tip:
        action.setToolTip(tip)
        action.setStatusTip(tip)
    if shortcut is not None:
        action.setShortcut(QKeySequence(shortcut))
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
    action.setCheckable(checkable)
    parent.addAction(action)
    return action


def _button(action, default=False):
    """A push button that triggers `action` and follows its text, tooltip
    and state."""
    button = QPushButton(action.text())
    button.setObjectName(action.objectName() + "Button")
    button.setDefault(default)
    button.setAutoDefault(default)

    def follow():
        if sip.isdeleted(button):
            return
        button.setText(action.text())
        button.setToolTip(action.toolTip())
        button.setEnabled(action.isEnabled())

    action.changed.connect(follow)
    button.clicked.connect(action.trigger)
    follow()
    return button


def _check(action):
    box = QCheckBox(action.text())
    box.setObjectName(action.objectName() + "Check")
    box.setToolTip(action.toolTip())
    box.setChecked(action.isChecked())
    box.toggled.connect(action.setChecked)
    action.toggled.connect(box.setChecked)
    return box


class ColorSchemeWindow(QMainWindow):
    """See the module docstring."""

    def __init__(self, plugin, parent=None):
        super().__init__(parent)
        self.setObjectName("studioColorSchemeWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._plugin = plugin
        self._scheme = None
        self._theme = None
        # The raw tokens QGIS shows now when they are not the saved theme's
        # (Apply), else None.
        self._shown = None
        self._saved_raw = None
        # A change of theme made here (save), not by the user elsewhere.
        self._busy = False
        self._closing = False
        self._rows = {}
        self._groups = []

        settings = QgsSettings()
        self._apply = _action(self, "studioSchemeApply", _t("Apply"),
                              _t("Show these colours in QGIS now, without saving them."), "Ctrl+Return")
        self._apply.triggered.connect(self.preview)
        self._save = _action(self, "studioSchemeSave", _t("Save to Theme"), "", QKeySequence.StandardKey.Save)
        self._save.triggered.connect(self.save)
        self._save_as = _action(self, "studioSchemeSaveAs", _t("Save as New Theme…"),
                                _t("Make a theme of your own with these colours and switch to it. "
                                   "The current theme keeps its colours."), "Ctrl+Shift+S")
        self._save_as.triggered.connect(self.save_as)
        self._cancel = _action(self, "studioSchemeCancel", _t("Cancel"),
                               _t("Close without saving; QGIS shows the theme's saved colours again."),
                               QKeySequence.StandardKey.Cancel)
        self._cancel.triggered.connect(self.cancel)
        self._reset_all = _action(self, "studioSchemeResetAll", _t("Reset All"), "")
        self._reset_all.triggered.connect(self.reset_all)
        self._show_all = _action(self, "studioSchemeShowAll", _t("All shades"),
                                 _t("Show every colour of the theme, not only the main ones."),
                                 checkable=True)
        self._show_all.setChecked(settings.value(SHOW_ALL_SETTING, False, type=bool))
        self._show_all.toggled.connect(self._show_all_toggled)
        self._live = _action(self, "studioSchemeLivePreview", _t("Preview while editing"),
                             _t("Apply each change to QGIS as you make it. Restyling QGIS takes a "
                                "moment, so it waits until you stop."), checkable=True)
        self._live.setChecked(settings.value(LIVE_SETTING, False, type=bool))
        self._live.toggled.connect(self._live_toggled)
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(LIVE_DELAY)
        self._live_timer.timeout.connect(self.preview)

        self._title = QLabel()
        self._title.setObjectName("studioSchemeTitle")
        font = self._title.font()
        font.setBold(True)
        self._title.setFont(font)
        hint = QLabel(_t("Hover over a colour to see what it paints. Click it to choose another one."))
        hint.setWordWrap(True)
        self._body = QWidget()
        self._body_layout = QVBoxLayout(self._body)
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self._body)
        self._message = QLabel()
        self._message.setWordWrap(True)
        self._message.setObjectName("studioSchemeMessage")

        options = QHBoxLayout()
        options.addWidget(_check(self._show_all))
        options.addWidget(_check(self._live))
        options.addStretch(1)
        options.addWidget(_button(self._reset_all))
        buttons = QHBoxLayout()
        buttons.addWidget(_button(self._apply))
        buttons.addStretch(1)
        buttons.addWidget(_button(self._save_as))
        buttons.addWidget(_button(self._save, default=True))
        buttons.addWidget(_button(self._cancel))
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self._title)
        layout.addWidget(hint)
        layout.addLayout(options)
        layout.addWidget(scroll, 1)
        layout.addWidget(self._message)
        layout.addLayout(buttons)
        self.setCentralWidget(central)
        self.resize(self._fit(QSize(560, 720)))
        QgsApplication.instance().themeChanged.connect(self._theme_changed)
        self.load()

    def _fit(self, size):
        parent = self.parentWidget()
        screen = (parent.screen() if parent is not None else None) or QApplication.primaryScreen()
        free = screen.availableGeometry()
        return QSize(min(size.width(), int(free.width() * 0.9)), min(size.height(), int(free.height() * 0.85)))

    # ---- Loading ----------------------------------------------------------

    def load(self):
        """The active Studio theme's colours as saved (changes dropped)."""
        self._live_timer.stop()
        self._theme = self._plugin.active_theme()
        self._scheme = None
        self._shown = None
        self._saved_raw = None
        for box in self._groups:
            box.setParent(None)
            box.deleteLater()
        self._groups = []
        self._rows = {}
        if self._theme is None:
            self.setWindowTitle(_t("Color Scheme"))
            self._title.setText(_t("No Studio theme is active."))
            self._message.setText(_t("Choose a Studio theme in Settings > Options > General > "
                                     "UI Theme, then open this window again."))
            self._update()
            return
        title, _name, folder = self._theme
        try:
            self._scheme = studio_scheme.Scheme(folder)
        except (OSError, KeyError, ValueError) as error:
            self._title.setText(title)
            self._message.setText(_t("The theme's colours could not be read: {error}").format(error=error))
            self._update()
            return
        self._title.setText(title)
        self._save.setToolTip(
            _t("Keep these colours in {theme}. Your colours are stored in the profile; "
               "the theme's own file is not changed, and Reset All then Save gives its colours back.")
            .format(theme=title) if not self._scheme.user else
            _t("Keep these colours in {theme}.").format(theme=title))
        self._reset_all.setToolTip(
            _t("Back to the colours {theme} comes with (Save to keep them).").format(theme=title)
            if not self._scheme.user else _t("Back to the colours last saved."))
        # What QGIS shows of the theme as saved.
        self._saved_raw = self._scheme.raw()
        self._build()
        self._refresh()
        self._message.setText("")

    def _build(self):
        values = self._scheme.defaults
        for group, rows in studio_scheme.GROUPS:
            box = QGroupBox(_t(group))
            lines = QVBoxLayout(box)
            row = 0
            for token, label, tip, main in rows:
                if token not in values:
                    continue
                try:
                    parse_color(values[token])
                except ValueError:
                    continue
                name = QLabel(_t(label))
                button = QgsColorButton()
                button.setObjectName("studioScheme_" + token[1:])
                button.setAllowOpacity(True)
                button.setColorDialogTitle(_t(label))
                button.setContext("studio_scheme")
                button.setFixedWidth(120)
                button.colorChanged.connect(lambda color, token=token: self._color_changed(token, color))
                # QgsColorButton makes actions of its own (its menu): every
                # action is named.
                for index, inner in enumerate(button.findChildren(QAction)):
                    if not inner.objectName():
                        inner.setObjectName(f"studioScheme_{token[1:]}_action{index}")
                reset = _action(self, "studioSchemeReset_" + token[1:], _t("Reset"))
                reset.setIcon(QgsApplication.getThemeIcon("mActionUndo.svg"))
                reset.triggered.connect(lambda _checked=False, token=token: self._reset(token))
                tool = QToolButton()
                tool.setObjectName("studioSchemeReset_" + token[1:] + "Button")
                tool.setDefaultAction(reset)
                tool.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                tool.setAutoRaise(True)
                # Hidden while the colour is the theme's: its column stays,
                # so the colours line up across the groups.
                policy = tool.sizePolicy()
                policy.setRetainSizeWhenHidden(True)
                tool.setSizePolicy(policy)
                name.setBuddy(button)
                # One widget per colour, hidden whole with "All shades" off;
                # the colour buttons have one width, so they line up.
                line = QWidget()
                line.setObjectName("studioSchemeRow_" + token[1:])
                row_layout = QHBoxLayout(line)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.addWidget(name, 1)
                row_layout.addWidget(button)
                row_layout.addWidget(tool)
                lines.addWidget(line)
                self._rows[token] = (name, button, tool, reset, label, tip, main, line)
                row += 1
            if row:
                self._body_layout.addWidget(box)
                self._groups.append(box)
        self._body_layout.addStretch(1)
        self._show_all_toggled(self._show_all.isChecked(), store=False)

    # ---- Showing the colours ----------------------------------------------

    def _refresh(self):
        """Every button shows its colour now (mixed and following shades
        move with the colours they come from)."""
        if self._scheme is None:
            return
        try:
            values = self._scheme.resolved()
        except (KeyError, ValueError) as error:
            self._message.setText(str(error))
            return
        for token, (name, button, tool, reset, label, tip, _main, _line) in self._rows.items():
            color = _qcolor(values[token])
            if button.color() != color:
                blocked = button.blockSignals(True)
                button.setColor(color)
                button.blockSignals(blocked)
            button.setDefaultColor(_qcolor(self._scheme.defaults[token]))
            own = self._scheme.is_set(token)
            font = name.font()
            font.setItalic(own)
            name.setFont(font)
            tool.setVisible(own)
            reset.setEnabled(own)
            reset.setToolTip(_t("Back to the theme's colour"))
            name.setToolTip(self._tip(token, label, tip, values[token]))
            button.setToolTip(name.toolTip())
        self._update()

    def _tip(self, token, label, tip, value):
        lines = [f"<b>{_t(label)}</b>", _t(tip)]
        sources = self._scheme.follows(token)
        if sources and not self._scheme.is_set(token):
            names = ", ".join(_t(studio_scheme.LABELS.get(s, s)) for s in sources)
            lines.append("<i>" + _t("Follows: {names}, until you set it yourself.").format(names=names) + "</i>")
        elif self._scheme.is_set(token):
            lines.append("<i>" + _t("Set by you.") + "</i>")
        lines.append(f"<span style='font-family: monospace'>{token}: {value}</span>")
        return "<p>" + "<br>".join(lines) + "</p>"

    def _update(self):
        scheme = self._scheme
        changed = scheme is not None and scheme.changed()
        self.setWindowModified(changed)
        if self._theme is not None:
            self.setWindowTitle(_t("Color Scheme") + f" — {self._theme[0]}[*]")
        raw = scheme.raw() if scheme is not None else None
        showing = self._shown if self._shown is not None else self._saved_raw
        self._apply.setEnabled(scheme is not None and raw != showing)
        self._save.setEnabled(changed)
        self._save_as.setEnabled(scheme is not None)
        self._reset_all.setEnabled(scheme is not None and bool(scheme.values))
        self._cancel.setText(_t("Cancel") if changed or self._shown is not None else _t("Close"))

    def _show_all_toggled(self, on, store=True):
        if store:
            QgsSettings().setValue(SHOW_ALL_SETTING, bool(on))
        for *_widgets, main, line in self._rows.values():
            line.setVisible(on or main)
        for box in self._groups:
            box.setVisible(any(on or main for *_widgets, main, line in self._rows.values()
                               if line.parentWidget() is box))

    def _live_toggled(self, on):
        QgsSettings().setValue(LIVE_SETTING, bool(on))
        if on:
            self._changed()

    # ---- Editing ----------------------------------------------------------

    def _color_changed(self, token, color):
        if self._scheme is None or not color.isValid():
            return
        self._scheme.set(token, _value(color))
        self._refresh()
        self._changed()

    def _reset(self, token):
        if self._scheme is None:
            return
        self._scheme.reset(token)
        self._refresh()
        self._changed()

    def reset_all(self):
        if self._scheme is None:
            return
        self._scheme.reset_all()
        self._refresh()
        self._changed()

    def _changed(self):
        if self._live.isChecked() and self._apply.isEnabled():
            self._live_timer.start()

    # ---- Leaving ----------------------------------------------------------

    def preview(self):
        """QGIS shows the colours now (nothing saved)."""
        self._live_timer.stop()
        if self._scheme is None:
            return
        raw = self._scheme.raw()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            shown = self._plugin.preview_scheme(raw)
        finally:
            QApplication.restoreOverrideCursor()
        if shown:
            self._shown = raw
            self._message.setText("")
        else:
            self._message.setText(_t("These colours could not be shown (see the Studio Themes log)."))
        self._update()

    def _restore(self):
        """The theme as saved, if QGIS shows anything else."""
        self._live_timer.stop()
        if self._shown is None:
            return
        self._shown = None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._plugin.refresh_theme()
        finally:
            QApplication.restoreOverrideCursor()

    def save(self):
        """The active theme keeps the colours; QGIS shows it rebuilt."""
        scheme = self._scheme
        if scheme is None or not scheme.changed():
            return
        title = self._theme[0]
        try:
            if scheme.user:
                studio_scheme.write_user_theme(scheme.folder, {**scheme.values, **scheme.following()})
            else:
                studio_scheme.write_scheme(scheme.folder, title, scheme.values, scheme.following())
        except OSError as error:
            QMessageBox.warning(self, _t("Color Scheme"), _t("Could not save: {error}").format(error=error))
            return
        self._shown = None
        self._busy = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._plugin.refresh_theme()
        finally:
            QApplication.restoreOverrideCursor()
            self._busy = False
        scheme.saved = dict(scheme.values)
        self._closing = True
        self.close()

    def save_as(self):
        """A new theme of one's own with these colours, switched to."""
        scheme = self._scheme
        if scheme is None:
            return
        title, _name, _folder = self._theme
        taken = self._plugin.theme_names()
        suggestion = _t("My {theme}").format(theme=title.removeprefix("Studio "))
        while True:
            name, ok = QInputDialog.getText(
                self, _t("Save as New Theme"), _t("Name of the new theme (listed as \"Studio <name>\"):"),
                QLineEdit.EchoMode.Normal, suggestion,
            )
            if not ok:
                return
            name = name.strip()
            problem = studio_scheme.name_problem(name, taken)
            if problem is None:
                break
            QMessageBox.warning(self, _t("Save as New Theme"), _t(problem))
            suggestion = name
        try:
            folder = studio_scheme.write_new_theme(name, scheme.folder, title,
                                                   {**scheme.values, **scheme.following()})
        except OSError as error:
            QMessageBox.warning(self, _t("Save as New Theme"), _t("Could not save: {error}").format(error=error))
            return
        self._shown = None
        self._busy = True
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            added = self._plugin.add_user_theme(name, folder)
        finally:
            QApplication.restoreOverrideCursor()
            self._busy = False
        if not added:
            QMessageBox.warning(self, _t("Save as New Theme"),
                                _t("The theme was saved but could not be shown (see the Studio Themes log)."))
            self.load()
            return
        self._closing = True
        self.close()

    def cancel(self):
        """Cancel: changes dropped without asking, the theme as saved shown."""
        self._closing = True
        self.close()

    def follow_active(self):
        """Opened again while shown: on the active theme if it changed."""
        if self._plugin.active_theme() != self._theme:
            self.load()

    def closeEvent(self, event):  # pylint: disable=invalid-name
        """Closing is Cancel: changes not saved are dropped (asked first)
        and QGIS shows the theme as saved."""
        if not self._closing and self._scheme is not None and self._scheme.changed():
            answer = QMessageBox.question(
                self, _t("Color Scheme"), _t("Discard the colours you have not saved?"),
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Discard:
                event.ignore()
                return
        self._closing = False
        self._restore()
        if self._scheme is not None:
            self._scheme.values = dict(self._scheme.saved)
        event.accept()
        super().closeEvent(event)

    def _theme_changed(self, *_args):
        """Another theme chosen while the window is open (Settings >
        Options): its colours are shown, changes not saved are dropped."""
        if self._busy or sip.isdeleted(self) or not self.isVisible():
            return
        # Whatever was previewed was replaced by QGIS's switch.
        self._shown = None
        QTimer.singleShot(0, self._reload_after_switch)

    def _reload_after_switch(self):
        if sip.isdeleted(self):
            return
        current = self._plugin.active_theme()
        if current != self._theme:
            self.load()
            if current is not None:
                self._message.setText(_t("The theme was changed: showing its colours."))

    def disconnect_signals(self):
        try:
            QgsApplication.instance().themeChanged.disconnect(self._theme_changed)
        except (TypeError, RuntimeError):
            pass

