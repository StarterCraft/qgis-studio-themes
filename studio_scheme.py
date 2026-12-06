"""Colour schemes of one's own (Plugins > QGIS Studio Themes > Color
Scheme…, the window is studio_scheme_editor).

The Studio themes differ only in their themes/<folder>/variables.qss. The
user can change those colours in two ways, both kept in the profile, which
the plugin's updates leave alone (`<profile>/studio_themes/`):

- **The theme's own colours changed**: `schemes/<folder>.qss` holds only
  the colours set, read after the theme's variables.qss (so a plugin update
  still reaches every colour not set). Deleting it gives the theme its own
  colours back. A theme of one's own is changed in its own file instead.
- **A new theme**: `themes/<slug>/variables.qss`, a whole copy of the
  theme it was made from with the colours set, its name in the first line
  (`/* Studio theme: <name> */`). Registered as "Studio <name>" like the
  plugin's own, under the folder key `user-<slug>` (USER_PREFIX).

Shades that follow: most themes write their shades as plain colours
(`@accent_hover: #94c262`), so a changed accent would leave its hover
shade behind. FOLLOWERS ties each such shade to the colours it was made
from; while the user has not set the shade itself it is recomputed from
them with the relation it has in the theme (see derive). Shades written as
mix() of other tokens follow by themselves.

Pure Python apart from the profile path (no widgets), so the model can be
checked outside QGIS.
"""
import colorsys
import re
from pathlib import Path

from .studio_tokens import TOKEN, format_color, parse_color, parse_tokens, resolve_tokens

THEMES_DIR = Path(__file__).parent / "themes"
SHARED_TOKENS = THEMES_DIR / "base.qss"
# Folder keys of the themes of one's own (never a folder of themes/).
USER_PREFIX = "user-"
NAME_LINE = re.compile(r"\A\s*/\*\s*Studio theme:\s*(.+?)\s*(?:\*/)?\s*$", re.M)
# Written above the shades that follow (schemes/<folder>.qss): what comes
# after it is recomputed from the colours above it when the file is read.
FOLLOWING = "/* Shades that follow the colours above"
NAME_MAX = 40
BAD_NAME = re.compile(r"[\\/:*?\"<>|\x00-\x1f]")

# ---- What each colour paints ------------------------------------------------
# (group, [(token, label, what it paints, main)]): `main` colours always
# show, the others under "All shades". English, translated through
# studio_i18n (context "scheme").
GROUPS = (
    ("Accent", (
        ("@accent", "Accent", "The theme's main colour: checked check boxes and radio buttons, the "
         "default button, the focused field's edge, the current tab's mark, progress bars, sliders, "
         "the ribbon's first tab, the selection rectangle. Selected rows, hovered menu items and "
         "active tools are tinted with it.", True),
        ("@accent_hover", "Accent under the pointer", "The default button, checked boxes, slider "
         "handles and the ribbon's first tab under the pointer.", False),
        ("@accent_pressed", "Accent pressed", "The default button while pressed, the ribbon's first "
         "tab while open, visited links.", False),
        ("@accent_disabled", "Accent unavailable", "Checked boxes and progress bars that cannot be "
         "used.", False),
        ("@accent_indeterminate", "Partly checked", "Check boxes of groups with only some items on.",
         False),
        ("@accent_translucent", "Selection rectangle", "The translucent fill of the rectangle drawn "
         "while selecting.", False),
        ("@on_accent", "Text on the accent", "Text and check marks on the accent: the default button, "
         "the ribbon's first tab, the tick in check boxes.", True),
    )),
    ("Surfaces", (
        ("@bg_window", "Window", "The main window, dialogs, toolbars, the ribbon's tab row, menu bar "
         "and status bar, tab pages. Lines, hover and pressed tints are mixed from it.", True),
        ("@bg_dock", "Panels", "Panels (Layers, Browser, Processing Toolbox…), their title bars and "
         "toolbars.", True),
        ("@bg_base", "Fields and lists", "Input fields, combo boxes, spin boxes, check boxes, colour "
         "buttons, the attribute table's headers and the code editors' paper.", True),
        ("@bg_menu", "Menus and tooltips", "Menus, drop-down lists, tooltips and the message bar.",
         True),
        ("@ribbon_page", "Ribbon page", "The ribbon's page under the tabs and its current tab.", False),
        ("@header_bg", "Table headers", "Column and row headers of tables and lists, alternate rows.",
         False),
        ("@bg_statusbar", "Splash band", "The band at the bottom of the theme's splash screen (dark "
         "themes).", False),
    )),
    ("Text", (
        ("@text", "Text", "Labels, values, menu items, panels' text, tooltips. Icons, lines and hover "
         "tints are mixed from it.", True),
        ("@text_bright", "Selected text", "Text of selected rows, current tabs, checked tool buttons "
         "and hovered menu items; icons in selected rows.", True),
        ("@text_dim", "Secondary text", "The status bar, table headers, tabs not chosen, menu "
         "sections, the ribbon's captions and notes, toolbar names.", True),
        ("@text_light", "Panel titles", "The title bars of panels.", False),
        ("@text_disabled", "Unavailable text", "Menu items, buttons and fields that cannot be used.",
         False),
        ("@text_placeholder", "Hints in fields", "The grey hint in an empty field.", False),
    )),
    ("Lines", (
        ("@line", "Structural lines", "The lines under the menu bar and the rows of toolbars, between "
         "toolbars, around the ribbon and its groups, panel splitters.", True),
        ("@divider", "Frames", "Frames of lists, group boxes, tab pages and the code editor; toolbar "
         "separators; the status bar's top line.", False),
        ("@divider_strong", "Stronger frames", "Edges of buttons and check boxes that cannot be used, "
         "the attribute table's headers.", False),
        ("@field_border", "Field edges", "Edges of input fields, combo boxes and colour buttons.",
         False),
        ("@field_border_hover", "Field edges under the pointer", "Edges of fields under the pointer "
         "and of check boxes and radio buttons.", False),
        ("@menu_edge", "Popup edges", "The edge around menus, drop-down lists and tooltips.", False),
        ("@grid", "Table grid", "The grid lines of tables.", False),
    )),
    ("States", (
        ("@tool_hover", "Tool under the pointer", "Tool buttons, menu bar items and small buttons "
         "under the pointer.", False),
        ("@tool_checked", "Active tool", "Tools that are on (Pan, Identify…) and checked buttons.",
         True),
        ("@control_bg", "Buttons", "Push buttons and the trough of progress bars.", False),
        ("@control_hover", "Buttons under the pointer", "Push buttons and slider grooves under the "
         "pointer.", False),
        ("@menu_hover", "Menu item under the pointer", "Hovered items of menus and drop-down lists.",
         False),
        ("@panel_row_selected", "Selected rows in panels", "Selected rows of Layers, Browser and "
         "the Processing Toolbox.", False),
        ("@row_selected", "Selected rows", "Selected rows of tables and lists.", False),
        ("@scroll_handle", "Scroll bars", "The handles of scroll bars.", False),
    )),
    ("Icons", (
        ("@icon", "Icons", "Monochrome icons (Colourful icons keep their own colours; the window "
         "colour still sets their light or dark look).", True),
        ("@icon_accent", "Icon badges", "Accent marks in icons: badges and the active-state dot.",
         False),
        ("@icon_selected", "Icons in selected rows", "Icons of selected rows in page lists, Browser "
         "and the Processing Toolbox.", False),
        ("@icon_disabled", "Unavailable icons", "Icons of commands that cannot be used.", False),
    )),
    ("Messages", (
        ("@info", "Information", "The stripe of information messages in the message bar.", False),
        ("@success", "Success", "The stripe of success messages in the message bar.", False),
        ("@warning", "Warning", "The stripe of warnings in the message bar.", False),
        ("@danger", "Error", "The stripe of errors in the message bar and red badges in icons "
         "(remove, delete).", False),
    )),
)
LABELS = {token: label for _group, rows in GROUPS for token, label, _tip, _main in rows}

# Shades written as plain colours in the themes, and the colours they are
# made from: ("mix", a, b) keeps the shade's place between a and b (and
# its small offset from that line), ("shift", a) its hue, saturation and
# lightness offsets from a.
FOLLOWERS = {
    "@accent_hover": ("shift", "@accent"),
    "@accent_pressed": ("shift", "@accent"),
    "@accent_checked_border": ("shift", "@accent"),
    "@accent_translucent": ("shift", "@accent"),
    "@accent_disabled": ("mix", "@bg_window", "@accent"),
    "@accent_indeterminate": ("mix", "@bg_window", "@accent"),
    "@bg_dock": ("mix", "@bg_window", "@text"),
    "@bg_menu": ("mix", "@bg_window", "@text"),
    "@bg_statusbar": ("mix", "@bg_window", "@text"),
    "@bg_disabled": ("mix", "@bg_window", "@text"),
    "@bg_alt": ("mix", "@bg_base", "@text"),
    "@text_dim": ("mix", "@bg_window", "@text"),
    "@text_light": ("mix", "@bg_window", "@text"),
    "@text_header": ("mix", "@bg_window", "@text"),
    "@text_disabled": ("mix", "@bg_window", "@text"),
    "@text_placeholder": ("mix", "@bg_base", "@text"),
    "@scrollbar_handle_hover": ("mix", "@bg_base", "@text"),
}


# ---- Files --------------------------------------------------------------------

def profile_dir():
    from qgis.core import QgsApplication  # pylint: disable=import-outside-toplevel
    return Path(QgsApplication.qgisSettingsDirPath()) / "studio_themes"


def schemes_dir():
    return profile_dir() / "schemes"


def user_themes_dir():
    return profile_dir() / "themes"


def is_user(folder):
    return folder.startswith(USER_PREFIX)


def scheme_file(folder):
    """The colours set for one of the plugin's themes (may not exist)."""
    return schemes_dir() / f"{folder}.qss"


def own_file(folder):
    """The theme's own variables.qss: the plugin's, or the user's theme's."""
    if is_user(folder):
        return user_themes_dir() / folder[len(USER_PREFIX):] / "variables.qss"
    return THEMES_DIR / folder / "variables.qss"


def variables_files(folder):
    """The files a theme's colours are read from, in order (later wins):
    its own variables.qss, then the colours set for it, if any."""
    files = [own_file(folder)]
    if not is_user(folder):
        override = scheme_file(folder)
        if override.is_file():
            files.append(override)
    return files


def theme_raw(folder, without_scheme=False):
    """The unresolved tokens of a theme: base.qss, its variables and (unless
    `without_scheme`) the colours set for it."""
    files = variables_files(folder)[:1 if without_scheme else None]
    return parse_tokens(SHARED_TOKENS.read_text(encoding="utf-8"),
                        *(path.read_text(encoding="utf-8") for path in files))


def read_scheme(folder):
    """The colours the user set for one of the plugin's themes ({token:
    value}), without the shades that follow them."""
    path = scheme_file(folder)
    if is_user(folder) or not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    return parse_tokens(text.split(FOLLOWING, 1)[0])


def write_scheme(folder, theme_name, values, following):
    """Keep `values` (colours set) and `following` (shades computed from
    them) as the colours of the plugin's theme `folder`; no colours: the
    file is removed, the theme shows its own."""
    path = scheme_file(folder)
    if not values:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"/* Your colours for {theme_name} (Plugins > QGIS Studio Themes > Color Scheme…).",
        " * Read after the theme's own variables.qss. Delete this file to give the",
        " * theme its own colours back. */",
    ]
    lines += [f"{token}: {value};" for token, value in sorted(values.items())]
    if following:
        lines += ["", FOLLOWING + " (written again when they change). */"]
        lines += [f"{token}: {value};" for token, value in sorted(following.items())]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def substitute(text, values):
    """`text` (a variables.qss) with each `@token: value;` of `values`
    rewritten in place; tokens it does not define are added at the end."""
    added = []
    for token, value in values.items():
        pattern = re.compile(rf"(?m)^([ \t]*{re.escape(token)}[ \t]*:[ \t]*)[^;\n]*;?")
        text, count = pattern.subn(lambda match, value=value: f"{match.group(1)}{value};", text, count=1)
        if not count:
            added.append(f"{token}: {value};")
    if added:
        text = text.rstrip("\n") + "\n\n/* Colours set with Color Scheme…. */\n" + "\n".join(added) + "\n"
    return text


def theme_name_of(path):
    """The name in a theme file's first line, None without one."""
    try:
        with open(path, encoding="utf-8") as handle:
            head = handle.read(400)
    except OSError:
        return None
    match = NAME_LINE.match(head)
    return match.group(1).strip() if match else None


def user_themes():
    """{display name (without "Studio "): folder key} of the themes of
    one's own that read and resolve; others are skipped."""
    themes = {}
    root = user_themes_dir()
    if not root.is_dir():
        return themes
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        path = folder / "variables.qss"
        name = theme_name_of(path)
        if not name or name in themes:
            continue
        key = USER_PREFIX + folder.name
        try:
            tokens = resolve_tokens(theme_raw(key))
            parse_color(tokens["@bg_window"])
        except (OSError, KeyError, ValueError):
            continue
        themes[name] = key
    return themes


def name_problem(name, taken):
    """Why `name` cannot name a new theme (English, to translate), or None.
    `taken`: the names in use (without "Studio ")."""
    name = name.strip()
    if not name:
        return "Enter a name."
    if len(name) > NAME_MAX:
        return "The name is too long."
    if BAD_NAME.search(name):
        return "The name cannot contain \\ / : * ? \" < > |"
    if name.casefold() in {other.casefold() for other in taken}:
        return "A theme with this name already exists."
    return None


def new_theme_folder(name):
    """A free folder for a new theme named `name` (its key, USER_PREFIX +
    slug)."""
    slug = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:30] or "theme"
    root = user_themes_dir()
    candidate, number = slug, 2
    while (root / candidate).exists():
        candidate, number = f"{slug}_{number}", number + 1
    return USER_PREFIX + candidate


def write_new_theme(name, source_folder, source_name, values):
    """Write the theme `name`: the variables of `source_folder` with
    `values` (every colour set, shades that follow included). Returns its
    folder key."""
    folder = new_theme_folder(name)
    path = own_file(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = own_file(source_folder).read_text(encoding="utf-8")
    if is_user(source_folder):
        text = NAME_LINE.sub("", text, count=1).lstrip("\n")
    header = (f"/* Studio theme: {name} */\n"
              f"/* Made from {source_name} with Plugins > QGIS Studio Themes > Color Scheme…. */\n\n")
    path.write_text(header + substitute(text, values), encoding="utf-8")
    return folder


def write_user_theme(folder, values):
    """Set `values` in the theme of one's own `folder`, in place."""
    path = own_file(folder)
    path.write_text(substitute(path.read_text(encoding="utf-8"), values), encoding="utf-8")


# ---- Shades that follow -------------------------------------------------------

def _rgb(value):
    return parse_color(value)


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def derive(kind, shade, before, after):
    """`shade` (a colour) moved the way its source colours moved from
    `before` to `after` (lists of colours, see FOLLOWERS)."""
    r, g, b, alpha = _rgb(shade)
    if kind == "shift":
        old, new = _rgb(before[0]), _rgb(after[0])
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        ho, lo, so = colorsys.rgb_to_hls(*(c / 255 for c in old[:3]))
        hn, ln, sn = colorsys.rgb_to_hls(*(c / 255 for c in new[:3]))
        # A grey source has no hue to keep an offset from: the shade takes
        # the new one.
        hue = hn if so < 0.04 else (h + hn - ho) % 1.0
        rgb = colorsys.hls_to_rgb(hue, _clamp(l + ln - lo), _clamp(s + sn - so))
        return format_color(tuple(c * 255 for c in rgb) + (alpha,))
    a0, b0 = (_rgb(v)[:3] for v in before)
    a1, b1 = (_rgb(v)[:3] for v in after)
    span = [y - x for x, y in zip(a0, b0)]
    length = sum(d * d for d in span)
    amount = sum((c - x) * d for c, x, d in zip((r, g, b), a0, span)) / length if length > 1e-6 else 0.0
    amount = _clamp(amount, -0.5, 1.5)
    rest = [c - (x + amount * d) for c, x, d in zip((r, g, b), a0, span)]
    moved = [_clamp(x + amount * (y - x) + e, 0.0, 255.0) for x, y, e in zip(a1, b1, rest)]
    return format_color(tuple(moved) + (alpha,))


def same_color(first, second):
    try:
        return format_color(parse_color(first)) == format_color(parse_color(second))
    except ValueError:
        return first.strip() == second.strip()


class Scheme:
    """The colours of one theme being edited: its own tokens (`base`), the
    colours set (`values`, as saved: `saved`) and the shades that follow
    them (`following()`)."""

    def __init__(self, folder):
        self.folder = folder
        self.user = is_user(folder)
        self.base = theme_raw(folder, without_scheme=True)
        self.defaults = resolve_tokens(self.base)
        self.saved = read_scheme(folder)
        self.values = dict(self.saved)

    def following(self, values=None):
        """{shade: colour} of the plain-colour shades whose sources were
        set (and which were not set themselves), for `values` (default:
        the colours set now)."""
        values = self.values if values is None else values
        first = resolve_tokens({**self.base, **values})
        shades = {}
        for shade, (kind, *sources) in FOLLOWERS.items():
            raw = self.base.get(shade)
            if shade in values or raw is None or TOKEN.search(raw):
                continue
            if all(same_color(first[s], self.defaults[s]) for s in sources):
                continue
            try:
                shades[shade] = derive(kind, self.defaults[shade], [self.defaults[s] for s in sources],
                                       [first[s] for s in sources])
            except (KeyError, ValueError):
                continue
        return shades

    def raw(self):
        """Every unresolved token as shown: the theme's, the colours set and
        the shades that follow."""
        raw = {**self.base, **self.values}
        raw.update(self.following())
        return raw

    def resolved(self):
        return resolve_tokens(self.raw())

    def follows(self, token):
        """The colours `token` follows (labels' tokens), () if none."""
        spec = FOLLOWERS.get(token)
        raw = self.base.get(token)
        if spec is None or raw is None or TOKEN.search(raw):
            return ()
        return tuple(spec[1:])

    def set(self, token, value):
        """Set `token` to `value`; the colour it would have anyway (the
        theme's, or one it follows or mixes) unsets it, so it keeps
        following."""
        without = {k: v for k, v in self.values.items() if k != token}
        natural = resolve_tokens({**self.base, **without, **self.following(without)}).get(token)
        if natural is not None and same_color(natural, value):
            self.values = without
        else:
            self.values[token] = value

    def reset(self, token):
        self.values.pop(token, None)

    def reset_all(self):
        self.values = {}

    def changed(self):
        return self.values != self.saved

    def is_set(self, token):
        return token in self.values
