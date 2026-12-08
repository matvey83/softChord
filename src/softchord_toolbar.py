"""The song toolbar above the song pane of the desktop editor.

MIRRORED UI: this toolbar mirrors the web app's song toolbar
(softChord_web/index.html .toolbar, softChord_web/viewer.css) and the iOS
app's (SoftChord/SoftChord/SongToolbar.swift). The buttons,
their order and groups, the icons (the SVGs in softChord_web/icons/toolbar/,
the one copy, bundled by softchord.spec), the tooltips, and when each button
shows or is dimmed are the same in all three apps: change them in all three.

Intended desktop differences (always-edit, desktop only; web and iOS keep
their own edit-to-enter toolbars):
- A song opens already editing. One segmented switch, labeled Chords and
  Lyrics, replaces the Edit Text and Edit Chords buttons. Ctrl/Cmd+K selects
  Chords and Ctrl/Cmd+L selects Lyrics.
- It wraps by the same width rule. When every button of the widest segment
  (Chords, with Transpose, chord buttons, and Discard and Save) fits on one
  row, all of them are on one row in every segment. When they do not, the
  Chords/Lyrics switch and the groups after it (chord buttons, Undo and
  Redo, Discard and Save) start the next row in every segment. The groups
  before them, and those groups among themselves, move whole to a new row
  when they do not fit. The width does not depend on the open segment, so
  switching does not move the rows. A separator is dropped at a row's start
  or end.
  It sits below the Number/Title and Notes fields, above the song.
- No Back button and no title: the song list and the Title field are always
  there. No "Changes do not persist" banner: Save writes the songbook.
- Copy, Print, Zoom, Undo, Redo and both font buttons are always shown.
  Transpose is shown on Chords and hidden on Lyrics. Chord Add and Delete
  are shown only on Chords. Discard and Save are shown only when the draft
  is dirty.
- Tooltips name the keyboard shortcut. The toolbar uses the menu bar's
  QActions where there is one, so both are dimmed together.
- The zoom percentage after the zoom buttons is plain text (not a button).
- Print opens the desktop print dialog for the selected songs.
- Desktop-only: a Fonts group after Zoom with "Select font for lyrics" and
  "Select font for chords" (the Settings menu's Lyrics Font and Chords Font
  dialogs). Their icons, font-lyrics.svg and font-chords.svg, sit with the
  others in softChord_web/icons/toolbar/ but are not drawn in index.html, so
  tools/export_toolbar_icons.js neither writes nor checks them.
- The icons take the palette's text colour (dark mode) and are drawn for
  1x, 2x and 3x screens.
"""

import os

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtSvg import QSvgRenderer

ICON_SIZE = 22

# Save is filled like web/iOS #edit-save: the palette accent, or #007aff with
# white text when the palette pair is too low in contrast to read.
SAVE_FALLBACK = ("#007aff", "#ffffff")
SAVE_MIN_CONTRAST = 3.0


def contrast_ratio(one, two):
    """WCAG contrast ratio of two QColors (1 to 21)."""
    def luminance(color):
        def channel(value):
            value /= 255.0
            return (value / 12.92 if value <= 0.03928
                    else ((value + 0.055) / 1.055) ** 2.4)
        return (0.2126 * channel(color.red()) + 0.7152 * channel(color.green())
                + 0.0722 * channel(color.blue()))
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def save_colors(accent, on_accent):
    """(fill, text) for the dirty Save button."""
    if contrast_ratio(accent, on_accent) >= SAVE_MIN_CONTRAST:
        return accent, on_accent
    return tuple(QtGui.QColor(name) for name in SAVE_FALLBACK)

# How-to text under the Chords and Lyrics segment tooltips.
CHORDS_HELP = (
    '<b>To add a new chord:</b><br>Press on a lyrics letter to select it, '
    'then press one of the following keys: A, B, C, D, E, F, or G. To '
    'create a minor chord, press the "M" key. To create advanced chords, '
    'double-click on the chord (a dialog box will open).<br><br>'
    '<b>To edit a chord:</b><br>Click on the chord to select it, then press '
    '"M" to toggle major/minor, or press another letter to assign a '
    'different note. Double-click on the chord for advanced '
    'modifications.<br><br><b>To move a chord:</b><br>Click on the chord to '
    'select it, and then use the "Left" or "Right" keys to move it relative '
    'to the lyrics below it. Alternatively you can simply drag it to the '
    'new place.<br><br><b>To duplicate a chord:</b><br>While holding the '
    '"Option" key, click and drag the chord. Alternatively you can use '
    'copy-and-paste.<br><br><b>To delete a chord:</b><br>Click on the chord '
    'to select it, and press the "Delete" key.'
)
LYRICS_HELP = (
    'Edit the lyrics of the song. As text is moved, added, or removed, '
    'chords follow their letters. Switch to Chords to change the chords.'
)
BUTTON_SIZE = 28


def icon_dir():
    """The SVGs: next to this file in the PyInstaller build, else the web app's."""
    here = os.path.dirname(os.path.abspath(__file__))
    bundled = os.path.join(here, "icons", "toolbar")
    if os.path.isdir(bundled):
        return bundled
    return os.path.join(here, os.pardir, "softChord_web", "icons", "toolbar")


def tinted_icon(name, color):
    """The toolbar SVG `name` drawn in `color`, sharp at 1x, 2x and 3x."""
    path = os.path.join(icon_dir(), name + ".svg")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return QtGui.QIcon()
    data = data.replace(b"#000000", color.name().encode("ascii"))
    renderer = QSvgRenderer(QtCore.QByteArray(data))
    icon = QtGui.QIcon()
    for scale in (1, 2, 3):
        side = ICON_SIZE * scale
        for mode, opacity in ((QtGui.QIcon.Mode.Normal, 1.0),
                              (QtGui.QIcon.Mode.Disabled, 0.35)):
            pixmap = QtGui.QPixmap(side, side)
            pixmap.fill(QtCore.Qt.GlobalColor.transparent)
            painter = QtGui.QPainter(pixmap)
            painter.setOpacity(opacity)
            renderer.render(painter)
            painter.end()
            icon.addPixmap(pixmap, mode)
    return icon


def _shortcut_text(action):
    keys = action.shortcut()
    if keys.isEmpty():
        return ""
    return " (%s)" % keys.toString(QtGui.QKeySequence.SequenceFormat.NativeText)


# Where a separator that is not drawn is put: left of the toolbar, clipped.
_OUT_OF_SIGHT = QtCore.QRect(-100, 0, 1, 20)


class _FlowLayout(QtWidgets.QLayout):
    """Left to right, onto the next row when an item does not fit.

    A separator item is shown only between two groups on the same row.
    widest() is the one-row width of the widest mode. When the area is
    narrower, the item with the "tailStart" property (the Chords / Lyrics
    switch) starts a new row, and so the items after it follow it.

    MIRRORED UI: viewer.js layoutToolbar, SongToolbar.swift SongToolbarFlow.
    """

    def __init__(self, parent=None, spacing=2, row_spacing=2, widest=None):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self._row_spacing = row_spacing
        self._widest = widest
        self.setContentsMargins(0, 2, 0, 2)

    def spacing(self):
        return self._spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return QtCore.Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._layout(QtCore.QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._layout(rect, True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        # _layout places every item at its size hint and never shrinks one,
        # so the widest hint is the narrowest width that fits. (A button's
        # minimum, from the style sheet's min-width, is smaller than that.)
        size = QtCore.QSize()
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.sizeHint())
        margins = self.contentsMargins()
        return size + QtCore.QSize(margins.left() + margins.right(),
                                   margins.top() + margins.bottom())

    def _layout(self, rect, apply):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(),
                             -margins.right(), -margins.bottom())
        items = [item for item in self._items if not item.isEmpty()]
        one_row = (self._widest is None
                   or self._widest() <= area.width())
        x, y, row_height = area.x(), area.y(), 0
        placed = []  # (item, rect) of the row being filled
        pending_sep = None
        rows = []
        dropped = []  # separators with no group before them on their row
        for item in items:
            hint = item.sizeHint()
            if item.widget().property("separator"):
                if placed:
                    if pending_sep is not None:
                        # Two in a row: a group between them is hidden.
                        dropped.append(pending_sep)
                    pending_sep = item
                else:
                    # No group before this separator on the row (a group
                    # ahead of it is hidden, such as Transpose on Lyrics).
                    dropped.append(item)
                continue
            sep_width = 0
            if pending_sep is not None:
                sep_width = pending_sep.sizeHint().width() + self._spacing
            width = hint.width()
            if item.widget().property("tailStart") and not one_row:
                # The edit groups start a row of their own.
                width = area.width() + 1
            if placed and x + sep_width + width > area.right() + 1:
                rows.append((placed, row_height))
                if pending_sep is not None:
                    placed_sep = (pending_sep, None)
                    rows[-1][0].append(placed_sep)
                y += row_height + self._row_spacing
                x, row_height, placed, pending_sep = area.x(), 0, [], None
                sep_width = 0
            if pending_sep is not None:
                sep_hint = pending_sep.sizeHint()
                placed.append((pending_sep, QtCore.QRect(
                    QtCore.QPoint(x, y), sep_hint)))
                x += sep_width
                pending_sep = None
            placed.append((item, QtCore.QRect(QtCore.QPoint(x, y), hint)))
            x += hint.width() + self._spacing
            row_height = max(row_height, hint.height())
        if placed:
            rows.append((placed, row_height))
        if pending_sep is not None:
            rows[-1][0].append((pending_sep, None))
        if apply:
            for item in dropped:
                item.widget().setGeometry(_OUT_OF_SIGHT)
            for row, height in rows:
                for item, geometry in row:
                    if geometry is None:
                        # A separator at a row's end is not drawn. It has a
                        # fixed size, so it is moved out of sight (an empty
                        # rect left it at the toolbar's top left, and the
                        # layout item does not place it left of 0).
                        item.widget().setGeometry(_OUT_OF_SIGHT)
                        continue
                    geometry.moveTop(geometry.top()
                                     + (height - geometry.height()) // 2)
                    item.setGeometry(geometry)
        total = y + (rows[-1][1] if rows else 0) - area.y()
        return total + margins.top() + margins.bottom()


class SongToolbar(QtWidgets.QWidget):
    """Copy+Print | Transpose | Zoom | Fonts | Chords/Lyrics | chords | undo | save."""

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session = session
        ui = session.ui
        self.setObjectName("song_toolbar")
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred,
                           QtWidgets.QSizePolicy.Policy.Preferred)
        self._icons = {}  # action -> SVG name, re-tinted on a palette change
        self._buttons = {}  # action -> its QToolButton
        self._order = []  # actions and "|" in toolbar order
        self._restyling = False
        self._built = False
        self._mode_hidden = set()  # group boxes hidden while editing
        self._flow = _FlowLayout(self, spacing=6, widest=self.widestRowWidth)

        def new(name, text, slot, tip=None):
            action = QtGui.QAction(text, self)
            action.setObjectName(name)
            action.setToolTip(tip or text)
            action.triggered.connect(slot)
            return action

        def proxy(action, text, tip=None):
            """A toolbar-only twin of a menu action that can be hidden alone."""
            twin = new(action.objectName() + "Tool", text,
                       lambda checked=False: action.trigger(),
                       (tip or text) + _shortcut_text(action))
            twin.setEnabled(action.isEnabled())
            action.changed.connect(lambda: twin.setEnabled(action.isEnabled()))
            return twin

        # Actions the menus do not have.
        self.transpose_down = new("actionTransposeDown", "Transpose Down",
                                  session.transposeDown, "Transpose down")
        self.transpose_up = new("actionTransposeUp", "Transpose Up",
                                session.transposeUp, "Transpose up")
        self.transpose_reset = new("actionTransposeReset", "Reset Transpose",
                                   session.transposeReset, "Reset transpose")
        self.transpose_reset.setEnabled(False)
        # Only text: the zoom-reset button and Cmd+0 reset the zoom.
        self.zoom_percent = QtGui.QAction("100%", self)
        self.zoom_percent.setObjectName("actionZoomPercent")
        self.chord_edit = new("actionChordEdit", "Add Chord",
                              session.editChordFromToolbar, "Add chord")
        self.chord_delete = new("actionChordDelete", "Delete Chord",
                                session.deleteSelectedChord, "Delete chord")
        self.undo = proxy(ui.actionUndo, "Undo")
        self.redo = proxy(ui.actionRedo, "Redo")
        self.discard = new("actionDiscardTool", "Discard", session.discardEdit,
                           "Put the song back to the last save")
        self.save = proxy(ui.actionSaveEdit, "Save",
                          "Save this song to the songbook")
        for action in (ui.actionChordEditorMode, ui.actionLyricEditorMode):
            action.setCheckable(True)
        # One segment stays selected. Clicking it again does not turn it off.
        self._segment_group = QtGui.QActionGroup(self)
        self._segment_group.setExclusive(True)
        self._segment_group.addAction(ui.actionChordEditorMode)
        self._segment_group.addAction(ui.actionLyricEditorMode)
        tips = (
            (ui.actionCopySongText, "Copy song text"),
            (ui.actionCopySongTextWithChords, "Copy song text (with chords)"),
            (ui.actionCopySongAsImage, "Copy song as image"),
            (ui.actionZoomOut, "Zoom out"),
            (ui.actionZoomActual, "Reset zoom (100%)"),
            (ui.actionZoomIn, "Zoom in"),
            (ui.actionPrint, "Print / Save as PDF…"),
            (ui.actionChordEditorMode, "Chords"),
            (ui.actionLyricEditorMode, "Lyrics"),
        )
        for action, tip in tips:
            action.setToolTip(tip + _shortcut_text(action))
        for action, help_html in ((ui.actionLyricEditorMode, LYRICS_HELP),
                                  (ui.actionChordEditorMode, CHORDS_HELP)):
            tip = action.toolTip().replace("&", "&amp;").replace("<", "&lt;")
            action.setToolTip("<qt>%s<br><br>%s</qt>" % (tip, help_html))
        # Desktop-only, the tooltips exactly as asked (no shortcut).
        ui.actionLyricsFont.setToolTip("Select font for lyrics")
        ui.actionChordsFont.setToolTip("Select font for chords")

        groups = (
            ((ui.actionCopySongText, "copy-text"),
             (ui.actionCopySongTextWithChords, "copy-chords"),
             (ui.actionCopySongAsImage, "copy-image"),
             (ui.actionPrint, "print")),
            ((self.transpose_down, "transpose-down"),
             (self.transpose_up, "transpose-up"),
             (self.transpose_reset, "transpose-reset")),
            ((ui.actionZoomOut, "zoom-out"),
             (ui.actionZoomActual, "zoom-reset"),
             (ui.actionZoomIn, "zoom-in"),
             (self.zoom_percent, "label")),
            ((ui.actionLyricsFont, "font-lyrics"),
             (ui.actionChordsFont, "font-chords")),
            ((ui.actionChordEditorMode, "segment-left"),
             (ui.actionLyricEditorMode, "segment-right")),
        )
        for num, group in enumerate(groups):
            # The Chords/Lyrics switch (the last) starts the next row when
            # the widest segment does not fit.
            self._addGroup(group, separator=bool(num),
                           tail_start=num == len(groups) - 1,
                           spacing=0 if num == len(groups) - 1 else 1)
        # Shown only while editing, without a separator, as on the web.
        self.chord_group = [self.chord_edit, self.chord_delete]
        self._addGroup(((self.chord_edit, "chord-edit"),
                        (self.chord_delete, "chord-delete"),
                        (self.undo, "chord-undo"),
                        (self.redo, "chord-redo")))
        self._addGroup(((self.discard, None), (self.save, None)))
        for action in (self.discard, self.save):
            self.widgetForAction(action).setProperty("textButton", True)
        for action in (self.discard, self.save):
            self.widgetForAction(action).setProperty("finishButton", True)
        self._built = True
        self._restyle()
        self.applyMode(None, False)

    def _addGroup(self, group, separator=False, tail_start=False, spacing=1):
        if separator:
            line = QtWidgets.QFrame(self)
            line.setObjectName("song_toolbar_separator")
            line.setProperty("separator", True)
            line.setFixedSize(1, 20)
            self._flow.addWidget(line)
            self._order.append("|")
        box = QtWidgets.QWidget(self)
        box.setProperty("tailStart", tail_start)
        row = QtWidgets.QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(spacing)
        for action, icon in group:
            if icon == "label":
                # A plain label that follows the action's text.
                label = QtWidgets.QLabel(action.text(), box)
                label.setObjectName("song_toolbar_" + action.objectName())
                label.setContentsMargins(0, 0, 0, 0)
                action.changed.connect(
                    lambda label=label, action=action:
                    label.setText(action.text()))
                self._buttons[action] = label
                self._order.append(action)
                row.addWidget(label)
                continue
            button = QtWidgets.QToolButton(box)
            button.setDefaultAction(action)
            button.setAutoRaise(True)
            button.setIconSize(QtCore.QSize(ICON_SIZE, ICON_SIZE))
            segment = icon.startswith("segment-") if icon else False
            button.setToolButtonStyle(
                QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly if segment
                else QtCore.Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setObjectName("song_toolbar_" + action.objectName())
            if segment:
                side = "left" if icon.endswith("left") else "right"
                button.setProperty("segment", side)
                button.setProperty("textButton", True)
            elif icon:
                self._icons[action] = icon
                action.setIconVisibleInMenu(False)
            self._buttons[action] = button
            self._order.append(action)
            row.addWidget(button)
            action.changed.connect(
                lambda action=action: self._syncVisible(action))
        self._flow.addWidget(box)

    def _syncVisible(self, action):
        """A hidden action hides its button, and a group with none shown."""
        button = self._buttons[action]
        if button.isHidden() != action.isVisible():
            return
        button.setVisible(action.isVisible())
        box = button.parentWidget()
        shown = any(not child.isHidden()
                    for child in box.findChildren(QtWidgets.QToolButton))
        box.setVisible(shown and box not in self._mode_hidden)

    def widgetForAction(self, action):
        return self._buttons.get(action)

    def toolbarActions(self):
        """The actions in toolbar order, "|" for a separator."""
        return list(self._order)

    def _restyle(self):
        """Icons and the flat web look in the palette's colours."""
        if self._restyling:
            return
        self._restyling = True
        try:
            palette = self.palette()
            text = palette.color(QtGui.QPalette.ColorRole.WindowText)
            for action, name in self._icons.items():
                action.setIcon(tinted_icon(name, text))
            window = palette.color(QtGui.QPalette.ColorRole.Window)
            dark = window.lightness() < 128
            hover = window.lighter(130) if dark else window.darker(106)
            border = window.lighter(170) if dark else window.darker(118)
            accent = palette.color(QtGui.QPalette.ColorRole.Highlight)
            on_accent = palette.color(QtGui.QPalette.ColorRole.HighlightedText)
            save, on_save = save_colors(accent, on_accent)
            self.setStyleSheet("""
QFrame#song_toolbar_separator { background: %(border)s; border: 0; }
#song_toolbar QToolButton { border: 1px solid transparent;
    border-radius: 8px; min-width: %(size)dpx; min-height: %(size)dpx;
    padding: 0; }
#song_toolbar QToolButton[textButton="true"] { padding: 0 6px; }
#song_toolbar QToolButton[finishButton="true"] { font-size: 15px; }
#song_toolbar QToolButton[segment="left"],
#song_toolbar QToolButton[segment="right"] { padding: 0 12px;
    font-size: 13px; border: 1px solid %(border)s; border-radius: 0; }
#song_toolbar QToolButton[segment="left"] { border-top-left-radius: 8px;
    border-bottom-left-radius: 8px; }
#song_toolbar QToolButton[segment="right"] { border-top-right-radius: 8px;
    border-bottom-right-radius: 8px; border-left-width: 0; }
#song_toolbar QToolButton:hover { background: %(hover)s;
    border-color: %(border)s; }
#song_toolbar QToolButton:pressed,
#song_toolbar QToolButton[active="true"] { background: %(border)s; }
#song_toolbar QToolButton[segment="left"]:checked,
#song_toolbar QToolButton[segment="right"]:checked,
#song_toolbar QToolButton[segment="left"][active="true"],
#song_toolbar QToolButton[segment="right"][active="true"] {
    background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; }
#song_toolbar QToolButton:disabled { background: transparent;
    border-color: transparent; }
#song_toolbar QToolButton#song_toolbar_actionSaveEditTool {
    background: %(save)s; color: %(on_save)s; border-color: %(save)s;
    font-weight: 600; }
#song_toolbar QToolButton#song_toolbar_actionSaveEditTool:hover:!pressed:!disabled {
    background: %(save_hover)s; border-color: %(save_hover)s; }
#song_toolbar QToolButton#song_toolbar_actionSaveEditTool:pressed {
    background: %(save_down)s; border-color: %(save_down)s; }
#song_toolbar QToolButton#song_toolbar_actionSaveEditTool:disabled {
    background: transparent; border-color: transparent; color: %(text)s;
    font-weight: normal; }
""" % {"size": BUTTON_SIZE, "hover": hover.name(), "border": border.name(),
       "accent": accent.name(), "on_accent": on_accent.name(),
       "save": save.name(), "on_save": on_save.name(),
       "save_down": save.darker(115).name(),
       "save_hover": save.darker(108).name(), "text": text.name()})
        finally:
            self._restyling = False

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QtCore.QEvent.Type.PaletteChange:
            self._restyle()

    def applyMode(self, mode, finish_shown):
        """No song (None), Lyrics ("text") or Chords ("chords")."""
        ui = self.session.ui
        for action, name in ((ui.actionChordEditorMode, "chords"),
                             (ui.actionLyricEditorMode, "text")):
            button = self.widgetForAction(action)
            active = mode == name
            if button.property("active") != active:
                button.setProperty("active", active)
                button.style().unpolish(button)
                button.style().polish(button)
            if action.isChecked() != active:
                action.setChecked(active)
        # Copy, Print, Zoom, fonts, Undo and Redo stay. Transpose is a whole
        # group, hidden on Lyrics (and when no song is open). The flow layout
        # skips a hidden box and drops the separator that would then start
        # the row or follow another one.
        for action, shown in self._modeBoxes(mode):
            box = self.widgetForAction(action).parentWidget()
            if shown:
                self._mode_hidden.discard(box)
            else:
                self._mode_hidden.add(box)
            box.setVisible(shown)
        for action, shown in self._modeActions(mode, finish_shown):
            action.setVisible(shown)
        # A group's layout item keeps the width it had before a button was
        # hidden. Activate the row so the next layout uses the buttons that
        # are showing.
        self._refreshFlowHints()

    def _refreshFlowHints(self):
        for index in range(self._flow.count()):
            widget = self._flow.itemAt(index).widget()
            layout = widget.layout() if widget is not None else None
            if layout is not None:
                layout.activate()
        self._flow.invalidate()

    def _modeBoxes(self, mode):
        """(an action of the group, whether its group shows) in this segment."""
        return ((self.transpose_down, mode == "chords"),)

    def _modeActions(self, mode, finish_shown):
        """(action, whether it shows) for the buttons shown by segment."""
        chords = mode == "chords"
        transpose = (self.transpose_down, self.transpose_up,
                     self.transpose_reset)
        return ([(action, chords) for action in transpose]
                + [(action, chords) for action in self.chord_group]
                + [(action, True) for action in (self.undo, self.redo)]
                + [(self.discard, finish_shown), (self.save, finish_shown)])

    def rowWidth(self, mode, finish_shown=True):
        """The width of the buttons of a mode on one row, shown or not.

        From each button's size hint, so it is the same whichever mode is
        open. MIRRORED UI: viewer.js rowWidth, SongToolbar.swift rowWidth.
        """
        hidden_boxes = {self.widgetForAction(action).parentWidget()
                        for action, shown in self._modeBoxes(mode)
                        if not shown}
        by_mode = dict(self._modeActions(mode, finish_shown))
        actions = {widget: action for action, widget in self._buttons.items()}
        spacing = self._flow.spacing()
        x, have_group, separator = 0, False, None
        for index in range(self._flow.count()):
            item = self._flow.itemAt(index)
            box = item.widget()
            if box.property("separator"):
                if have_group:
                    separator = item
                continue
            if box in hidden_boxes:
                continue
            row = box.layout()
            widths = []
            for num in range(row.count()):
                child = row.itemAt(num).widget()
                action = actions.get(child)
                if by_mode.get(action, action is None or action.isVisible()):
                    widths.append(child.sizeHint().width())
            if not widths:
                continue
            if separator is not None:
                x += separator.sizeHint().width() + spacing
                separator = None
            x += (sum(widths) + row.spacing() * (len(widths) - 1)
                  + spacing)
            have_group = True
        return max(0, x - spacing)

    def widestRowWidth(self):
        """The one-row width of Chords with Discard and Save showing.

        That segment has every button the toolbar can show at once.
        """
        if not self._built:
            return 0
        return self.rowWidth("chords", True)

    def isActive(self, action):
        return bool(self.widgetForAction(action).property("active"))

    def updateChordButtons(self, has_letter, has_chord, has_any_selected):
        self.chord_edit.setEnabled(has_letter)
        text = "Edit chord" if has_chord else "Add chord"
        self.chord_edit.setToolTip(text)
        self.chord_edit.setText(text.title())
        self.chord_delete.setEnabled(has_any_selected)

    def setZoomPercent(self, percent):
        self.zoom_percent.setText("%d%%" % percent)
