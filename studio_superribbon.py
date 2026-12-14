"""The super ribbon: every tab's page laid out one after another in a single
strip, scrolled as a whole (Settings > Super ribbon; studio_ribbon.Ribbon
puts it in place of the pages).

Each tab is a section: a mark with the tab's name (upright, or across) and
the tab's page. The ribbon's tabs stay above the strip: a click brings a
section to the left edge, and while the strip is scrolled the tab at the
left edge is the current one. With `snap`, the strip never rests between two
sections: scrolled far enough (SNAP_DISTANCE) it goes on to the next one,
else back.
"""
from qgis.PyQt.QtCore import QAbstractAnimation, QEasingCurve, QEvent, QPropertyAnimation, QRect, QSize, Qt, QTimer, QVariantAnimation, pyqtSignal
from qgis.PyQt.QtGui import QFont, QFontInfo, QPainter
from qgis.PyQt.QtWidgets import QApplication, QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QWidget

# The marks' names: "vertical" (reading upwards) or "horizontal".
TITLES = ("vertical", "horizontal")
# How far (px) past a section's edge a scroll goes on to the next section
# (one notch of a usual wheel is 120), and how long (ms) the strip rests
# before it snaps.
SNAP_DISTANCE = 100
SNAP_DELAY = 160
SCROLL_TIME = 220
# A section is the current one until less than this much of it is left.
FOLLOW_MARGIN = 48
# The marks' names: at most this size (px), and the room around them.
MARK_FONT = 12
MARK_PADDING = (4, 8)  # upright: beside the name; across: beside the name


def snap_goal(x, starts, end, view, forward):
    """Where the strip scrolled to `x` snaps to, as (x, section number), or
    None to stay. `starts`: the sections' left edges, `end`: the last one's
    right edge, `view`: the width shown, `forward`: the last scroll's
    direction. A section wider than the view scrolls freely until its right
    edge shows."""
    number = max((i for i, start in enumerate(starts) if start <= x), default=0)
    if not starts:
        return None
    left = starts[number]
    last = number == len(starts) - 1
    right = end if last else starts[number + 1]
    # Where the section rests: its left edge at the view's, or, of a wide
    # one, its right edge at the view's.
    rest = max(left, right - view)
    if x <= rest:
        return None
    if last:
        return rest, number
    far = min(SNAP_DISTANCE, (right - rest) / 2)
    onward = x - rest >= far if forward else right - x < far
    return (right, number + 1) if onward else (rest, number)


class _TabMark(QWidget):
    """A tab's name at the left of its section (style.qss
    QWidget#studioRibbonTabMark), upright or across."""

    def __init__(self, text, upright, parent=None):
        super().__init__(parent)
        self.setObjectName("studioRibbonTabMark")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        # In capitals, as the groups' names.
        self._text = text.upper()
        self._upright = upright
        font = QFont()
        if QFontInfo(font).pixelSize() > MARK_FONT:
            font.setPixelSize(MARK_FONT)
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

    def sizeHint(self):  # pylint: disable=invalid-name
        # In the stylesheet's font, not the one before it.
        self.ensurePolished()
        metrics = self.fontMetrics()
        if self._upright:
            return QSize(metrics.height() + 2 * MARK_PADDING[0], 0)
        return QSize(metrics.horizontalAdvance(self._text) + 2 * MARK_PADDING[1], metrics.height())

    def minimumSizeHint(self):  # pylint: disable=invalid-name
        # No height of its own: the ribbon's is the pages'.
        return QSize(self.sizeHint().width(), 0)

    def paintEvent(self, _event):  # pylint: disable=invalid-name
        painter = QPainter(self)
        painter.setFont(self.font())
        painter.setPen(self.palette().color(self.foregroundRole()))
        width, height = self.width(), self.height()
        if self._upright:
            painter.translate(0, height)
            painter.rotate(-90)
            width, height = height, width
        text = self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideRight, width - 4)
        painter.drawText(QRect(0, 0, width, height), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class PageSlide(QWidget):
    """The change from one tab's page to another's, one page at a time: over
    the stack of pages, pictures of both slide sideways as the super ribbon
    does. The new page is already there below, and gets the clicks."""

    def __init__(self, pages):
        super().__init__(pages)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()
        self._old = self._new = None
        self._forward = True
        self._motion = QVariantAnimation(self)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(1.0)
        self._motion.setDuration(SCROLL_TIME)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.valueChanged.connect(lambda _value: self.update())
        self._motion.finished.connect(self.stop)

    def run(self, change, forward):
        """Call `change` (shows the new page) and slide to it, from the
        right when `forward`. A slide still running goes on from what it
        shows."""
        pages = self.parentWidget()
        old = pages.grab()
        self.stop()
        change()
        self._old, self._new, self._forward = old, pages.grab(), forward
        self.setGeometry(pages.rect())
        self.raise_()
        self.show()
        self._motion.start()

    def stop(self):
        self._motion.stop()
        self.hide()
        self._old = self._new = None

    def paintEvent(self, _event):  # pylint: disable=invalid-name
        if self._old is None:
            return
        width = self.width()
        moved = round(width * self._motion.currentValue())
        sign = 1 if self._forward else -1
        painter = QPainter(self)
        painter.drawPixmap(-sign * moved, 0, self._old)
        painter.drawPixmap(sign * (width - moved), 0, self._new)
        painter.end()


class SuperStrip(QScrollArea):
    """The sections, in the tabs' order (see the module docstring)."""

    # The section (tab index) at the left edge after a scroll.
    reached = pyqtSignal(int)

    def __init__(self, titles, parent=None):
        super().__init__(parent)
        self.setObjectName("studioRibbonPage")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.snap = False
        # Whether it glides to a tab, or is there at once.
        self.animated = True
        self._titles = list(titles)
        self._content = QWidget()
        self._content.setObjectName("studioRibbonContent")
        layout = QHBoxLayout(self._content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._pages = {}
        self._marks = []
        self._sections = []
        for _title in titles:
            section = QWidget()
            section.setObjectName("studioRibbonContent")
            section.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
            row = QHBoxLayout(section)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(0)
            section.hide()
            layout.addWidget(section)
            self._sections.append(section)
            self._marks.append(None)
        # Room after the last section, so it too can reach the left edge.
        self._room = QWidget()
        self._room.setFixedWidth(0)
        layout.addWidget(self._room)
        layout.addStretch(1)
        self.setWidget(self._content)
        # Where the strip is: a section and how far into it. Kept when the
        # sections before it change their widths, or the window its own.
        self._anchor = (0, 0)
        # The section a running animation goes to.
        self._target = None
        self._forward = True
        self._fitting = False
        self._motion = QPropertyAnimation(self.horizontalScrollBar(), b"value", self)
        self._motion.setDuration(SCROLL_TIME)
        self._motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._motion.finished.connect(self._arrived)
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(SNAP_DELAY)
        self._rest.timeout.connect(self._snap)

    # ---- Sections ---------------------------------------------------------

    def set_titles(self, style):
        """The tabs' names on the strip as `style` (TITLES) says."""
        for index, title in enumerate(self._titles):
            old = self._marks[index]
            if old is not None:
                old.hide()
                old.deleteLater()
            mark = self._marks[index] = _TabMark(title, style != "horizontal", self._sections[index])
            self._sections[index].layout().insertWidget(0, mark)
            # Counted in the section's width from now on (refit).
            mark.show()
        self.refit()

    def set_page(self, index, page):
        """Tab `index`'s page; one without groups has no section."""
        self._pages[index] = page
        self._sections[index].layout().addWidget(page)
        page.show()
        # A page ends in a stretch: nothing else in it, nothing to show.
        self._sections[index].setVisible(page.layout().count() > 1)

    def take_page(self, index):
        """The page of tab `index`, out of the strip; None without one."""
        page = self._pages.pop(index, None)
        if page is not None:
            self._sections[index].layout().removeWidget(page)
            self._sections[index].hide()
            page.hide()
        return page

    def has_section(self, index):
        return not self._sections[index].isHidden()

    def _edges(self):
        """([tab index], [left edge], right edge of the last) of the
        sections shown, by their size hints: right also before Qt has laid
        them out."""
        indexes, starts, x = [], [], 0
        for index, section in enumerate(self._sections):
            if not section.isHidden():
                indexes.append(index)
                starts.append(x)
                x += section.sizeHint().width()
        return indexes, starts, x

    def refit(self):
        """Sections or the width changed: the room after the last one, and
        the strip back where it was."""
        if self._fitting:
            return
        self._fitting = True
        try:
            indexes, starts, end = self._edges()
            view = self.viewport().width()
            # All of them fit: nothing to scroll.
            room = max(0, view - (end - starts[-1])) if starts and end > view else 0
            self._room.setFixedWidth(room)
            # The scroll range at once, not at the next event-loop pass.
            self._content.layout().activate()
            QApplication.sendEvent(self._content, QEvent(QEvent.Type.LayoutRequest))
            index, offset = self._anchor
            if self._target is not None:
                index, offset = self._target, 0
                self._stop()
            if index in indexes:
                self._anchor = (index, offset)
                self.horizontalScrollBar().setValue(starts[indexes.index(index)] + offset)
        finally:
            self._fitting = False

    def resizeEvent(self, event):  # pylint: disable=invalid-name
        super().resizeEvent(event)
        self.refit()

    # ---- Scrolling --------------------------------------------------------

    def show_section(self, index, animate=True):
        """Bring tab `index`'s section to the left edge."""
        indexes, starts, _end = self._edges()
        if index in indexes:
            self._go(starts[indexes.index(index)], index, animate)

    def _go(self, x, index, animate=True):
        self._stop()
        bar = self.horizontalScrollBar()
        if not animate or not self.animated or not self.isVisible() or bar.value() == x:
            bar.setValue(x)
            self._anchor = (index, self._offset(index, x))
            return
        self._target = index
        self._motion.setStartValue(bar.value())
        self._motion.setEndValue(x)
        self._motion.start()

    def _offset(self, index, x):
        indexes, starts, _end = self._edges()
        return x - starts[indexes.index(index)] if index in indexes else 0

    def _arrived(self):
        if self._target is not None:
            self._anchor = (self._target, self._offset(self._target, self._motion.endValue()))
            self._target = None

    def _stop(self):
        self._rest.stop()
        self._target = None
        if self._motion.state() != QAbstractAnimation.State.Stopped:
            self._motion.stop()

    def wheelEvent(self, event):  # pylint: disable=invalid-name
        """The wheel scrolls the whole strip sideways."""
        bar = self.horizontalScrollBar()
        delta = event.angleDelta().y() or event.angleDelta().x()
        if bar.maximum() <= 0 or not delta:
            event.ignore()
            return
        self._stop()
        self._forward = delta < 0
        bar.setValue(bar.value() - delta)
        self._follow()
        if self.snap:
            self._rest.start()
        event.accept()

    def _follow(self):
        """Remember where the strip is, and tell which tab that is."""
        indexes, starts, _end = self._edges()
        if not indexes:
            return
        x = self.horizontalScrollBar().value()
        at = max(i for i, start in enumerate(starts) if start <= x)
        self._anchor = (indexes[at], x - starts[at])
        self.reached.emit(indexes[max(i for i, start in enumerate(starts) if i == at or start <= x + FOLLOW_MARGIN)])

    def _snap(self):
        indexes, starts, end = self._edges()
        goal = snap_goal(self.horizontalScrollBar().value(), starts, end, self.viewport().width(), self._forward)
        if goal is None:
            return
        x, number = goal
        self.reached.emit(indexes[number])
        self._go(x, indexes[number])
