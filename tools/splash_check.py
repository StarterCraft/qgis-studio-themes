"""Redraw every theme's splash into splashes/ and check the colour QGIS
will give its loading messages on it.

QGIS 4 (main.cpp) scales splash.png to 600 x 300 logical pixels times the
screen's device pixel ratio with smooth filtering, then (qgisapp.cpp)
writes its messages in the RGB inverse of the scaled picture's pixel at
(width / 2, height - 8). This script does the same for common DPRs and
checks that the messages come out as studio_splash.message_colour() says,
light, near-neutral and readable on the band.

Run with QGIS's Python, from the repository's parent folder or with it on
PYTHONPATH (Windows, OSGeo4W / standalone installer):

    "C:\\Program Files\\QGIS 4.2.3\\bin\\python-qgis.bat" tools\\splash_check.py

Exit code 0 when every theme passes.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
PACKAGE = ROOT.name

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QColor, QFontDatabase, QIcon, QImage, QPixmap  # noqa: E402

app = QgsApplication([], True)
app.initQgis()

import importlib  # noqa: E402

splash = importlib.import_module(f"{PACKAGE}.studio_splash")
tokens_module = importlib.import_module(f"{PACKAGE}.studio_tokens")

DPRS = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
MIN_CONTRAST = 7.0
MIN_LIGHTNESS = 0.80
MAX_SPREAD = 16  # max - min channel of the message colour


def themes():
    """{folder: display name} from the plugin's THEMES table (read as text:
    the plugin module needs a running QGIS interface to import)."""
    text = (ROOT / "qgis_studio_themes.py").read_text(encoding="utf-8")
    start = text.index("    THEMES = {")
    body = text[start:text.index("}", start)]
    found = {}
    for line in body.splitlines()[1:]:
        line = line.strip().rstrip(",")
        if ":" in line:
            name, folder = (part.strip().strip('"') for part in line.split(":", 1))
            found[folder] = name
    return found


def load_tokens(folder):
    return tokens_module.resolve_tokens(tokens_module.parse_tokens(
        (ROOT / "themes" / "base.qss").read_text(encoding="utf-8"),
        (ROOT / "themes" / folder / "variables.qss").read_text(encoding="utf-8"),
    ))


def luminance(color):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(color.red()) + 0.7152 * channel(color.green()) + 0.0722 * channel(color.blue())


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def qgis_message_colour(image, dpr):
    """What QGIS 4.2 does with splash.png on a screen of this DPR."""
    pixmap = QPixmap.fromImage(image)
    pixmap.setDevicePixelRatio(dpr)
    w, h = int(600 * dpr), int(300 * dpr)
    scaled = pixmap.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
    rgb = scaled.toImage().pixelColor(scaled.width() // 2, scaled.height() - 8)
    return QColor(255 - rgb.red(), 255 - rgb.green(), 255 - rgb.blue())


def main():
    for font_file in sorted((ROOT / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(font_file))
    for icon in (":/images/themes/default/mIconQgis.svg", ":/images/icons/qgis_icon.svg",
                 ":/images/icons/qgis-icon-60x60.png"):
        if not QIcon(icon).isNull():
            app.setWindowIcon(QIcon(icon))
            break
    out = ROOT / "splashes"
    out.mkdir(exist_ok=True)
    failures = 0
    for folder, name in themes().items():
        tokens = load_tokens(folder)
        image = splash.draw(tokens, name)
        image.save(str(out / f"{folder}.png"), "PNG")
        band = splash.band_colour(tokens)
        wanted = splash.message_colour(band)
        problems = []
        for dpr in DPRS:
            got = qgis_message_colour(image, dpr)
            if max(abs(got.red() - wanted.red()), abs(got.green() - wanted.green()),
                   abs(got.blue() - wanted.blue())) > 2:
                problems.append(f"DPR {dpr}: messages {got.name()}, expected {wanted.name()}")
        ratio = contrast(wanted, band)
        spread = max(wanted.getRgb()[:3]) - min(wanted.getRgb()[:3])
        if ratio < MIN_CONTRAST:
            problems.append(f"contrast {ratio:.1f} < {MIN_CONTRAST}")
        if wanted.lightnessF() < MIN_LIGHTNESS:
            problems.append(f"lightness {wanted.lightnessF():.2f} < {MIN_LIGHTNESS}")
        if spread > MAX_SPREAD:
            problems.append(f"tint spread {spread} > {MAX_SPREAD}")
        status = "FAIL" if problems else "ok"
        print(f"{status:4} {folder:13} band {band.name()}  messages {wanted.name()}  "
              f"contrast {ratio:4.1f}" + ("".join(f"\n       {p}" for p in problems)))
        failures += bool(problems)
    print(f"{len(themes()) - failures}/{len(themes())} themes pass")
    return 1 if failures else 0


if __name__ == "__main__":
    code = main()
    app.exitQgis()
    sys.exit(code)
