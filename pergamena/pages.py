"""Miniature: pannello laterale e griglia per riordinare le pagine."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QAbstractListModel, QMimeData, QModelIndex, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate

from .engine import PdfDoc
from .i18n import tr
from .theme import theme

MIME = "application/x-pergamena-pages"


class ThumbModel(QAbstractListModel):
    def __init__(self, pdf: PdfDoc, width: int, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.width = pdf, width
        self.cache: OrderedDict[int, QPixmap] = OrderedDict()
        self.queue: list[int] = []
        self.timer = QTimer(self, singleShot=True, interval=0)
        self.timer.timeout.connect(self._work)
        pdf.pagesChanged.connect(self._changed)

    def _changed(self, pages) -> None:
        if pages is None:
            self.beginResetModel()
            self.cache.clear()
            self.queue.clear()
            self.endResetModel()
            return
        for i in pages:
            self.cache.pop(i, None)
        if pages:
            self.dataChanged.emit(self.index(min(pages)), self.index(max(pages)))

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else self.pdf.count

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        i = index.row()
        if not index.isValid() or i >= self.pdf.count:
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return tr("Pagina {0}").format(i + 1) if role == Qt.ItemDataRole.AccessibleTextRole else str(i + 1)
        if role == Qt.ItemDataRole.DecorationRole:
            if i in self.cache:
                self.cache.move_to_end(i)
                return self.cache[i]
            if i in self.queue:
                self.queue.remove(i)
            self.queue.append(i)
            del self.queue[:-40]        # scorrendo in fretta contano solo le ultime richieste
            self.timer.start()
        return None

    def _work(self) -> None:
        if self.pdf.doc is None or not self.queue:
            return
        i = self.queue.pop()
        if i < self.pdf.count:
            w, h = self.pdf.size(i)
            ratio = 2 if theme.scale > 1 else 1.5
            img = self.pdf.render(i, self.width * ratio / max(w, h))
            self.cache[i] = QPixmap.fromImage(img)
            while len(self.cache) > 250:
                self.cache.popitem(last=False)
            self.dataChanged.emit(self.index(i), self.index(i))
        if self.queue:
            self.timer.start()

    def flags(self, index):
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return base | Qt.ItemFlag.ItemIsDragEnabled if index.isValid() else base | Qt.ItemFlag.ItemIsDropEnabled

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, indexes):
        data = QMimeData()
        data.setData(MIME, ",".join(str(i.row()) for i in indexes).encode())
        return data

    def supportedDropActions(self):
        return Qt.DropAction.MoveAction


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, side: int, parent=None) -> None:
        super().__init__(parent)
        self.side = side

    def sizeHint(self, _option, _index) -> QSize:
        return QSize(self.side + theme.px(28), self.side + theme.px(44))

    def paint(self, p: QPainter, option, index) -> None:
        pal = theme.p
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = option.rect.adjusted(4, 4, -4, -4)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            p.setBrush(QColor(pal.tint if chosen else pal.raised))
            p.setPen(QPen(QColor(pal.accent), 2) if chosen else Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 10, 10)
        if option.state & QStyle.StateFlag.State_HasFocus:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(pal.focus), 2))
            p.drawRoundedRect(r.adjusted(-2, -2, 2, 2), 11, 11)
        text_h = theme.px(24)
        area = r.adjusted(8, 8, -8, -text_h)
        pix = index.data(Qt.ItemDataRole.DecorationRole)
        if pix:
            size = pix.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            box = QRect(area.center().x() - size.width() // 2, area.center().y() - size.height() // 2,
                        size.width(), size.height())
            p.drawPixmap(box, pix)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(pal.control), 1))
            p.drawRect(box)
        p.setPen(QColor(pal.accent if chosen else pal.muted))
        p.drawText(QRect(r.left(), r.bottom() - text_h, r.width(), text_h), Qt.AlignmentFlag.AlignCenter,
                   index.data(Qt.ItemDataRole.DisplayRole))
        p.restore()


class ThumbList(QListView):
    activatedPage = Signal(int)
    movePages = Signal(list, int)
    filesDropped = Signal(list, int)
    menuRequested = Signal(object)

    def __init__(self, pdf: PdfDoc, side: int, grid: bool, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.grid = pdf, grid
        self.thumbs = ThumbModel(pdf, side, self)
        self.setModel(self.thumbs)
        self.setItemDelegate(ThumbDelegate(side, self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if grid
                              else QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setAccessibleName(tr("Pagine da organizzare") if grid else tr("Miniature delle pagine"))
        self._drop = -1
        if grid:
            self.doubleClicked.connect(lambda ix: self.activatedPage.emit(ix.row()))
            self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.customContextMenuRequested.connect(lambda p: self.menuRequested.emit(self.mapToGlobal(p)))
        else:
            self.clicked.connect(lambda ix: self.activatedPage.emit(ix.row()))

    def pages(self) -> list[int]:
        return sorted(ix.row() for ix in self.selectionModel().selectedIndexes())

    def select_pages(self, pages: list[int]) -> None:
        from PySide6.QtCore import QItemSelectionModel
        model = self.selectionModel()
        model.clearSelection()
        for i in pages:
            if i < self.thumbs.rowCount():
                model.select(self.thumbs.index(i), QItemSelectionModel.SelectionFlag.Select)
        if pages and pages[0] < self.thumbs.rowCount():
            model.setCurrentIndex(self.thumbs.index(pages[0]), QItemSelectionModel.SelectionFlag.NoUpdate)
            self.scrollTo(self.thumbs.index(pages[0]))

    def _position(self, pos) -> int:
        ix = self.indexAt(pos)
        if ix.isValid():
            r = self.visualRect(ix)
            return ix.row() + (pos.x() > r.center().x())
        rows = [(self.visualRect(self.thumbs.index(i)), i) for i in range(self.thumbs.rowCount())]
        before = [i for r, i in rows if r.bottom() < pos.y() or (r.top() <= pos.y() and r.right() < pos.x())]
        return max(before) + 1 if before else 0

    def startDrag(self, _actions) -> None:
        from PySide6.QtGui import QDrag
        drag = QDrag(self)
        chosen = self.selectionModel().selectedIndexes()
        drag.setMimeData(self.thumbs.mimeData(chosen))
        if chosen and (pix := chosen[0].data(Qt.ItemDataRole.DecorationRole)):
            drag.setPixmap(pix.scaledToWidth(theme.px(80), Qt.TransformationMode.SmoothTransformation))
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasFormat(MIME) or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e) -> None:
        self._drop = self._position(e.position().toPoint())
        self.viewport().update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, _e) -> None:
        self._drop = -1
        self.viewport().update()

    def dropEvent(self, e) -> None:
        dest, self._drop = self._position(e.position().toPoint()), -1
        data = e.mimeData()
        if data.hasFormat(MIME) and e.source() is self:
            pages = [int(v) for v in bytes(data.data(MIME)).decode().split(",") if v]
            e.setDropAction(Qt.DropAction.MoveAction)
            e.accept()
            QTimer.singleShot(0, lambda: self.movePages.emit(pages, dest))
        elif data.hasUrls():
            files = [u.toLocalFile() for u in data.urls() if u.isLocalFile()]
            e.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.filesDropped.emit(files, dest))
        self.viewport().update()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        n = self.thumbs.rowCount()
        if self._drop < 0 or not n:
            return
        r = self.visualRect(self.thumbs.index(min(self._drop, n - 1)))
        x = r.left() if self._drop < n else r.right()
        p = QPainter(self.viewport())
        p.setPen(QPen(QColor(theme.p.accent), 4))
        p.drawLine(x, r.top() + 6, x, r.bottom() - 6)
