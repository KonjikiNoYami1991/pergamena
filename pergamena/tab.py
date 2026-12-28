"""Una scheda: vista del documento, griglia pagine, pannelli laterali."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .engine import PdfDoc
from .i18n import tr
from .pages import ThumbList
from .panels import AttachmentsPanel, CommentsPanel, ReaderPanel, SearchPanel, SignaturesPanel, TocPanel
from .theme import theme
from .view import PageView
from .widgets import button, icon_button, label

PANELS = (("thumbs", "file", tr("Pagine")), ("toc", "bookmark", tr("Segnalibri")), ("search", "search", tr("Cerca")),
          ("comments", "message-square", tr("Commenti")), ("signatures", "signature", tr("Firme")),
          ("attachments", "paperclip", tr("Allegati")))


class DocTab(QWidget):
    def __init__(self, pdf: PdfDoc, settings, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.settings = pdf, settings
        self.envelope = ""         # busta .p7m da cui viene il documento
        self.reports: list | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.banner = QFrame(objectName="banner")
        row = QHBoxLayout(self.banner)
        row.setContentsMargins(16, 6, 10, 6)
        self.banner_text = label("", wrap=True)
        self.banner_button = button("")
        row.addWidget(self.banner_text, 1)
        row.addWidget(self.banner_button)
        row.addWidget(icon_button("x", tr("Nascondi avviso"), self.banner.hide))
        self.banner.hide()
        self._banner_slot = None
        self.banner_button.clicked.connect(lambda: self._banner_slot and self._banner_slot())
        outer.addWidget(self.banner)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)
        self.rail = QFrame(objectName="rail")
        rail = QVBoxLayout(self.rail)
        rail.setContentsMargins(4, 8, 4, 8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(False)
        self.rail_buttons = {}
        for key, icon, name in PANELS:
            b = icon_button(icon, name, lambda k=key: self.toggle_panel(k), "rail")
            b.setText(name)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            self.rail_buttons[key] = b
            rail.addWidget(b)
        rail.addStretch(1)
        body.addWidget(self.rail)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)
        body.addWidget(self.splitter, 1)
        self.sidebar = QStackedWidget(objectName="sidebar")
        self.thumbs = ThumbList(pdf, theme.px(150), grid=False)
        self.toc = TocPanel(pdf)
        self.search = SearchPanel(pdf)
        self.comments = CommentsPanel(pdf)
        self.signatures = SignaturesPanel()
        self.attachments = AttachmentsPanel(pdf)
        self.panels = {"thumbs": self.thumbs, "toc": self.toc, "search": self.search, "comments": self.comments,
                       "signatures": self.signatures, "attachments": self.attachments}
        for w in self.panels.values():
            self.sidebar.addWidget(w)
        self.splitter.addWidget(self.sidebar)

        self.center = QStackedWidget()
        self.center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.view = PageView(pdf, settings)
        self.grid = ThumbList(pdf, theme.px(180), grid=True)
        self.pair = QSplitter(Qt.Orientation.Horizontal)     # la vista e, se richiesta, una seconda
        self.pair.setChildrenCollapsible(False)
        self.pair.addWidget(self.view)
        self.second: PageView | None = None
        self.center.addWidget(self.pair)
        self.center.addWidget(self.grid)
        self.splitter.addWidget(self.center)
        self.reader = ReaderPanel(pdf, settings)
        self.reader.hide()
        self.splitter.addWidget(self.reader)
        for k, stretch in enumerate((0, 1, 0)):
            self.splitter.setStretchFactor(k, stretch)
        self.splitter.setSizes([theme.px(226), theme.px(900), theme.px(360)])
        self.set_widths()

        self.panel = ""
        if settings.get("side_panel"):
            self.show_panel("toc" if len(pdf.toc()) > 2 else "thumbs")
        else:
            self.sidebar.hide()
        self._late = QTimer(self, singleShot=True, interval=250)
        self._late.timeout.connect(self._refresh)
        pdf.pagesChanged.connect(self._changed)
        self.view.pageChanged.connect(self._page)
        self.thumbs.activatedPage.connect(self.view.go_to)
        self.toc.goTo.connect(lambda p: p >= 0 and self.view.go_to(p))
        self.search.hitsChanged.connect(self._hits)
        self.comments.picked.connect(self._pick_annot)
        self.reader.closed.connect(lambda: self.show_reader(False))
        self.reader.highlight.connect(self._reading)
        self.reader.pageRequested.connect(self.view.go_to)
        QTimer.singleShot(0, lambda: self.thumbs.select_pages([self.view.page]))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit_rail()

    def _fit_rail(self) -> None:
        """In una finestra bassa restano le icone, senza schiacciarle."""
        style = Qt.ToolButtonStyle
        for kind in (style.ToolButtonTextUnderIcon, style.ToolButtonIconOnly):
            for b in self.rail_buttons.values():
                b.setToolButtonStyle(kind)
            if sum(b.sizeHint().height() + 6 for b in self.rail_buttons.values()) + 16 < self.height():
                break
        for b in self.rail_buttons.values():        # larghi quanto il nome più lungo: in tedesco non si taglia
            b.setMinimumWidth(0)
        width = max(b.sizeHint().width() for b in self.rail_buttons.values())
        for b in self.rail_buttons.values():
            b.setMinimumWidth(width)

    def set_widths(self) -> None:
        self._fit_rail()
        self.sidebar.setMinimumWidth(theme.px(214))
        self.center.setMinimumWidth(theme.px(240))
        self.reader.setMinimumWidth(theme.px(280))
        self.splitter.setSizes([theme.px(226), theme.px(900), theme.px(360)])

    # ------------------------------------------------------------ pannelli
    def toggle_panel(self, key: str) -> None:
        if self.panel == key and self.sidebar.isVisible():
            self.hide_panel()
        else:
            self.show_panel(key)

    def hide_panel(self) -> None:
        self.panel = ""
        self.sidebar.hide()
        self.settings.set("side_panel", False)
        self._sync_rail()

    def show_panel(self, key: str) -> None:
        self.panel = key
        self.sidebar.setCurrentWidget(self.panels[key])
        self.sidebar.show()
        self.settings.set("side_panel", True)
        self._sync_rail()
        if key == "search":
            self.search.set_start(self.view.page)
            self.search.field.setFocus()
            self.search.field.selectAll()
        elif key in ("comments", "attachments"):
            self.panels[key].refresh()

    def _sync_rail(self) -> None:
        for k, b in self.rail_buttons.items():
            b.setChecked(k == self.panel)
            theme.set_icon(b, next(i for n, i, _ in PANELS if n == k), "accent" if k == self.panel else "")

    def _changed(self, _pages) -> None:
        self._late.start()

    def _refresh(self) -> None:
        """Aggiorna solo ciò che si vede, dopo una raffica di modifiche."""
        if self.pdf.doc is None:
            return
        self.toc.refresh()
        if self.panel in ("comments", "attachments"):
            self.panels[self.panel].refresh()
        if self.panel == "search" and self.search.field.text().strip():
            self.search.set_start(self.view.page)
            self.search.start()
        elif not self.search.hits:
            pass
        else:
            self.search.hits, self.search.current = [], -1
            self.search.list.clear()
        if self.reader.isVisible():
            self.reader.load(self.view.page, force=True)
        self.thumbs.select_pages([self.view.page])

    def _page(self, i: int) -> None:
        self.thumbs.select_pages([i])
        if self.reader.isVisible() and self.reader.speaker.state == "stopped":
            self.reader.load(i)

    def _hits(self, hits: list, current: int) -> None:
        moved = current != self.view.hit_index or hits is not self.view.hits
        self.view.hits, self.view.hit_index = hits, current
        if 0 <= current < len(hits) and moved:
            self.view.show_rect(hits[current].page, hits[current].quads[0].rect)
        self.view.viewport().update()

    def _pick_annot(self, annot) -> None:
        self.view.selected = annot
        self.view.show_rect(annot.page, annot.rect)
        self.view.viewport().update()

    def _reading(self, page: int, rects) -> None:
        self.view.reading = (page, rects) if rects else None
        if rects:
            self.view.show_rect(page, rects[0])
        self.view.viewport().update()

    def show_reader(self, on: bool) -> None:
        self.reader.setVisible(on)
        if on:
            self.reader.load(self.view.page, force=True)
        else:
            self.reader.stop()

    def show_second(self, on: bool) -> None:
        """Lo stesso documento due volte: la seconda vista serve a guardare, si modifica nella prima."""
        if on and self.second is None:
            self.second = PageView(self.pdf, self.settings)
            self.second.setAccessibleName(tr("Seconda vista del documento"))
            self.second.set_tool("hand")
            self.second.linkActivated.connect(
                lambda link: link.get("page", -1) >= 0 and self.second.go_to(link["page"]))
            self.pair.addWidget(self.second)
            QTimer.singleShot(0, lambda: self.second.go_to(self.view.page))
        if self.second:
            self.second.setVisible(on)
            self.pair.setSizes([1000, 1000])

    def show_grid(self, on: bool) -> None:
        self.center.setCurrentWidget(self.grid if on else self.pair)
        self.rail.setVisible(not on)
        self.sidebar.setVisible(not on and bool(self.panel))
        if on:
            self.view.close_editor()
            self.show_reader(False)
            self.grid.select_pages([self.view.page])
            self.grid.setFocus()

    def current_pages(self) -> list[int]:
        """Pagine su cui agire: quelle scelte nella griglia, altrimenti la corrente."""
        if self.center.currentWidget() is self.grid:
            return self.grid.pages()
        return [self.view.page]

    def show_banner(self, text: str, action: str = "", slot=None) -> None:
        self.banner_text.setText(text)
        self.banner_button.setText(action)
        self.banner_button.setVisible(bool(action))
        self._banner_slot = slot
        self.banner.show()

    def shutdown(self) -> None:
        self.reader.stop()
        self.search.timer.stop()
        self.view.close_editor(save=False)
        self.view.set_auto(False)
        self.pdf.close()
