"""I comandi giusti accanto a ciò che si è appena scelto, come nei lettori più recenti."""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout

from .edit_ops import ImageTarget
from .i18n import tr
from .theme import theme
from .widgets import ColorButton, icon_button, separator

TEXT = ("copy", "t:highlight", "t:underline", "t:strikeout", "|", "find_selected", "speak_selected", "|",
        "t:redact_text")
IMAGE = ("image_replace", "image_align", "image_export", "|", "delete_selected")
NOTE = ("*color", "edit_note", "|", "delete_selected")


class QuickBar(QFrame):
    """Compare dopo una scelta; le stesse voci sono anche nel menu del tasto destro e nelle barre."""

    def __init__(self, view, window) -> None:
        super().__init__(view, objectName="floating")
        self.view, self.window_ = view, window
        self.setAccessibleName(tr("Comandi per la selezione"))
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(5, 4, 5, 4)
        self.row.setSpacing(2)
        self.kind = ()
        self.hide()
        view.selectionSettled.connect(self.refresh)

    def refresh(self) -> None:
        v = self.view
        if v.selection and v.selection[1] != v.selection[2] and v.tool == "select":
            self._fill(TEXT)
        elif isinstance(v.selected, ImageTarget):
            self._fill(IMAGE)
        elif v.selected is not None:
            self._fill(NOTE)
        else:
            self.hide()
            return
        self.place()

    def _fill(self, names: tuple) -> None:
        if names != self.kind:
            self.kind = names
            while self.row.count():
                w = self.row.takeAt(0).widget()
                w.hide()
                w.deleteLater()
            for n in names:
                self.row.addWidget(self._item(n))
        for w in self.findChildren(ColorButton):
            if getattr(self.view.selected, "color", None) and len(self.view.selected.color) == 3:
                w.set_color(QColor.fromRgbF(*self.view.selected.color).name())

    def _item(self, name: str):
        win = self.window_
        if name == "|":
            return separator()
        if name == "*color":
            w = ColorButton(win.color_button.color, tr("Colore"))
            w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            w.setProperty("role", "")
            w.picked.connect(win.recolor_selected)
            return w
        act = win.acts[name]
        w = icon_button(act.property("icon_name"), act.toolTip(), act.trigger)
        w.setAccessibleName(act.text())
        w.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return w

    def place(self) -> None:
        """Sopra ciò che è scelto, o sotto se in alto non c'è posto. Fuori dalla finestra si nasconde."""
        box = self.view.selection_box()
        area = self.view.viewport().rect()
        if box is None or not box.intersects(area):
            self.hide()
            return
        self.adjustSize()
        size, gap = self.sizeHint(), theme.px(10)
        x = max(6, min(box.center().x() - size.width() // 2, area.width() - size.width() - 6))
        y = box.top() - size.height() - gap
        if y < 4:
            y = min(box.bottom() + gap, area.height() - size.height() - 4)
        self.setGeometry(QRect(x, y, size.width(), size.height()))
        self.show()
        self.raise_()


