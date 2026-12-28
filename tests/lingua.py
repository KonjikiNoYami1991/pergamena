"""Apre Pergamena in una lingua (PERGAMENA_LANG) e stampa in JSON ciò che non torna: lo lancia test_i18n."""
import json
import sys

from PySide6.QtCore import QEvent, QEventLoop, QTimer
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QDialog, QLabel, QLineEdit, QWidget


def settle(ms=40):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def clipped(root: QWidget) -> list[str]:
    """Testi che non entrano nel proprio controllo."""
    found = []
    for w in root.findChildren(QWidget):
        if not w.isVisible() or not isinstance(w, QAbstractButton | QLabel | QComboBox):
            continue
        if isinstance(w, QLabel) and (w.wordWrap() or not w.text()):
            continue
        text = w.currentText() if isinstance(w, QComboBox) else w.text()
        if text and w.width() + 1 < w.minimumSizeHint().width():
            found.append(f"{type(root).__name__}: «{text}» {w.width()} < {w.minimumSizeHint().width()}")
    return found


def unnamed(root: QWidget) -> list[str]:
    """Controlli che uno screen reader leggerebbe senza nome."""
    found = []
    for w in root.findChildren(QWidget):
        if w.isVisible() and isinstance(w, QAbstractButton | QLineEdit | QComboBox):
            text = w.text() if isinstance(w, QAbstractButton) else ""
            if not (w.accessibleName() or text or w.toolTip()) and w.objectName() not in ("qt_spinbox_lineedit",) \
                    and not w.objectName().startswith("qt_") and not isinstance(w.parent(), QComboBox):
                found.append(f"{type(root).__name__}: {type(w).__name__} senza nome")
    return found


def main(sample: str, scale: int) -> None:
    app = QApplication.instance() or QApplication([])
    from pergamena import i18n, mainwindow, ocr
    from pergamena.settings import Settings
    from pergamena.theme import load_fonts, theme
    app.setStyle("Fusion")
    load_fonts()
    theme.apply(app, "light", scale)
    win = mainwindow.MainWindow(Settings())
    errors: list[str] = []
    win.fail = lambda exc: errors.append(repr(exc))
    win.resize(1280, 900)
    win.show()
    settle()
    report = {"language": i18n.language(), "clipped": clipped(win), "unnamed": unnamed(win), "dialogs": []}
    win.open_path(sample)
    settle()
    report["clipped"] += clipped(win)
    report["unnamed"] += unnamed(win)

    def shut():
        w = QApplication.activeModalWidget() or QApplication.activePopupWidget()
        if isinstance(w, QDialog):
            report["dialogs"].append(type(w).__name__)
            report["clipped"] += clipped(w)
            report["unnamed"] += unnamed(w)
            w.reject()

    for name in ("settings", "shortcuts", "about", "properties", "a11y", "protect", "split", "crop", "numbers",
                 "watermark", "palette", "merge", "bookmark", "sign", "overlay", "layout", "booklet", "poster",
                 "compress", *(["ocr"] if ocr.languages() else [])):
        if name in win.acts:
            QTimer.singleShot(60, shut)
            win.acts[name].trigger()
            settle(10)
    report["errors"] = errors
    report["title"] = win.acts["settings"].text()
    for tab in win.all_tabs():
        tab.pdf.modified = False
    win.close()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    print("RAPPORTO" + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 100)
