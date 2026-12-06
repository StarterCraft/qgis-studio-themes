"""Team splash screens: the МДВ²С logo with one member's letter in their
colour, a greeting, QGIS's logo and versions. Run with QGIS's Python:
    python-qgis.bat tools/team_splashes.py <logo.png> <out dir>
"""
import sys
from pathlib import Path

from qgis.PyQt.QtCore import QRectF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QPen
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
QGIS_LOGO = Path(r"C:\Program Files\QGIS 4.4.0\apps\qgis\svg\logos\qgis-logo.svg")
QGIS_VERSION = "4.4"
PLUGIN_VERSION = next(l.split("=")[1].strip() for l in
                      (ROOT / "metadata.txt").read_text(encoding="utf-8").splitlines()
                      if l.startswith("version="))
W, H = 1977, 946          # QGIS's own splash size (scaled to 600x300 at start)

# Letter areas of the 2000x2000 logo: (x0, x1, y0, y1)
LETTERS = {
    "М": (0, 671, 0, 2000),
    "Д": (671, 1026, 0, 2000),
    "В": (1026, 1451, 0, 2000),
    "²": (1284, 1451, 0, 962),
    "С": (1451, 2000, 0, 2000),
}
# name, letter, Dark, Main, Light, Extra Light
TEAM = [
    ("stepan", "Степан", "С", "63ad9e", "91cabd", "c2e2d7", "e2eee5"),
    ("misha", "Миша", "М", "b28024", "d08c2c", "f0c391", "f8ebdf"),
    ("vladik", "Владик", "²", "4F7538", "B9E339", "8CBA2A", "4F9338"),
    ("varvara", "Варваря", "В", "8e4787", "b77ca9", "d19ab7", "edd6e2"),
    ("dasha", "Даша", "Д", "922b1e", "dc4b43", "e5999a", "f8d2ce"),
]


def letter_of(x, y):
    x0, x1, y0, y1 = LETTERS["²"]
    if x0 <= x < x1 and y0 <= y < y1:
        return "²"
    for name, (x0, x1, _, _) in LETTERS.items():
        if name != "²" and x0 <= x < x1:
            return name


def tinted_logo(src, letter, colour):
    """The logo cropped to its ink, black, the chosen letter in colour."""
    img = src.convertToFormat(QImage.Format.Format_ARGB32)
    out = QImage(img.size(), QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    c = QColor(colour)
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            p = img.pixelColor(x, y)
            ink = 255 - (p.red() + p.green() + p.blue()) // 3
            if ink < 8:
                continue
            xs.append(x), ys.append(y)
            base = c if letter_of(x, y) == letter else QColor(0, 0, 0)
            out.setPixelColor(x, y, QColor(base.red(), base.green(), base.blue(), ink))
    return out.copy(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)


def font(family, px, weight=QFont.Weight.Normal):
    f = QFont(family)
    f.setPixelSize(int(px))
    f.setWeight(weight)
    return f


def draw(logo, name, dark, main, light, extra, family):
    image = QImage(W, H, QImage.Format.Format_RGB32)
    image.fill(QColor("#FFFFFF"))
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                     | QPainter.RenderHint.SmoothPixmapTransform)
    m = 110
    # Header, as on the team's slides: small caps line and a rule in the colour.
    p.setFont(font(family, 26, QFont.Weight.DemiBold))
    p.setPen(QColor("#9A9A9A"))
    p.drawText(QRectF(m, 52, 1200, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
               "QGIS STUDIO  |  ПРОЕКТНЫЙ СЕМИНАР")
    p.fillRect(QRectF(m, 104, W - 2 * m, 7), QColor(main))

    # Team logo, left
    lh = 300
    lw = logo.width() * lh / logo.height()
    top = 230
    p.drawImage(QRectF(m, top, lw, lh), logo)
    # Greeting
    p.setFont(font(family, 92, QFont.Weight.DemiBold))
    p.setPen(QColor("#111111"))
    hello = "Привет, "
    y = top + lh + 70
    p.drawText(QRectF(m, y, 1200, 120), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hello)
    hx = m + p.fontMetrics().horizontalAdvance(hello)
    p.setPen(QColor(dark))
    p.drawText(QRectF(hx, y, 1200, 120), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{name}!")

    # Divider
    dx = 1290
    p.fillRect(QRectF(dx, top, 3, 450), QColor(extra))

    # QGIS logo and versions, right
    rx = dx + 80
    rw = W - m - rx
    svg = QSvgRenderer(str(QGIS_LOGO))
    sh = rw * 149.235 / 500.713
    svg.render(p, QRectF(rx, top + 10, rw, sh))
    y = top + sh + 60
    p.setFont(font(family, 40, QFont.Weight.DemiBold))
    p.setPen(QColor("#111111"))
    p.drawText(QRectF(rx, y, rw, 56), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
               f"QGIS {QGIS_VERSION}")
    p.setFont(font(family, 32))
    p.setPen(QColor("#555555"))
    p.drawText(QRectF(rx, y + 60, rw, 48), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
               f"Studio Themes {PLUGIN_VERSION}")
    p.setPen(QColor(dark))
    p.drawText(QRectF(rx, y + 112, rw, 48), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
               "Powered by Claude")

    # Accent: the member's four colours as a strip, bottom right
    sw, sy = 54, H - 150
    for i, c in enumerate((dark, main, light, extra)):
        p.fillRect(QRectF(W - m - (4 - i) * sw, sy, sw, 18), QColor(c))
    # Thin rule above QGIS's loading messages (they are drawn at the bottom
    # centre in the inverse of the white there: black).
    p.fillRect(QRectF(m, sy + 30, W - 2 * m, 2), QColor("#E4E4E4"))
    p.end()
    return image


def main():
    app = QApplication(sys.argv)
    family = QFontDatabase.applicationFontFamilies(
        QFontDatabase.addApplicationFont(str(ROOT / "fonts" / "Inter-SemiBold.ttf")))[0]
    QFontDatabase.addApplicationFont(str(ROOT / "fonts" / "Inter-Regular.ttf"))
    src = QImage(sys.argv[1])
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for key, name, letter, dark, main_, light, extra in TEAM:
        logo = tinted_logo(src, letter, "#" + main_)
        draw(logo, name, "#" + dark, "#" + main_, "#" + light, "#" + extra, family).save(
            str(out / f"{key}.png"))
        print(key)


main()
