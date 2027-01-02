"""Avvio: argomenti, istanza unica, gestione degli errori."""
from __future__ import annotations

import argparse
import contextlib
import logging
import os
import sys
import threading
import zlib
from pathlib import Path

from . import APP_ID, APP_NAME, __build_date__, __version__, i18n
from .i18n import tr


def _parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="pergamena", description=tr("Lettore ed editor PDF"))
    p.add_argument("files", nargs="*", metavar="FILE", help=tr("documenti da aprire"))
    p.add_argument("--version", action="version", version=f"{APP_NAME} {__version__} ({__build_date__})")
    p.add_argument("--new-window", action="store_true", help=tr("non usa la finestra già aperta"))
    p.add_argument("--selftest", action="store_true", help=tr("controlla che il programma sia completo ed esce"))
    return p.parse_args(argv)


def selftest() -> int:
    """Importa tutto, crea, modifica e rilegge un PDF, apre e chiude la finestra."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import dataclasses
    import tempfile

    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication

    from . import export, layout, ocr, reflow, speech, squeeze, tools, verifica, web, word
    from .engine import PdfDoc
    from .paths import ASSETS
    from .settings import Settings
    from .theme import load_fonts, theme

    def note(_kind, _context, text: str) -> None:
        """Senza schermo Qt ripete due avvisi che non contano: gli altri si vedono."""
        if not any(known in text for known in ("propagateSizeHints", "Cannot find font directory")):
            print(text, file=sys.stderr)
    qInstallMessageHandler(note)
    app = QApplication.instance() or QApplication([APP_NAME])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_STATE_HOME"] = os.environ["XDG_DATA_HOME"] = tmp
        settings = Settings()
        load_fonts()
        theme.apply(app, "dark", 100)
        import pymupdf
        path = str(Path(tmp) / "prova.pdf")
        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "Prova interna")
        doc.save(path)
        from .mainwindow import MainWindow
        win = MainWindow(settings)
        win.show()
        tab = win.open_path(path)
        block = reflow.blocks(tab.pdf, 0)[0]
        reflow.rewrite(tab.pdf, block, [reflow.Piece("Riuscita", block.style)])
        tab.pdf.save()
        for _ in range(20):
            app.processEvents()
        ok = "Riuscita" in PdfDoc.open(path).page(0).get_text() and (ASSETS / "icons" / "x.svg").exists()
        report = verifica.verify(path, online=False)
        ok = ok and not report.error and any(c.isdigit() for c in report.trust)     # il numero della Trusted List
        doc = pymupdf.open(path)
        for r in range(3):
            doc[0].draw_line((72, 400 + 30 * r), (272, 400 + 30 * r))
            doc[0].draw_line((72 + 100 * r, 400), (72 + 100 * r, 460))
        doc[0].insert_text((80, 420), "Voce")
        doc[0].insert_text((180, 420), "Importo")
        model = layout.analyse(layout.copy(doc))
        found, guessed = export.tables(doc, model)
        ok = ok and not guessed and export.to_xlsx(found)[:2] == b"PK"
        ok = ok and word.to_docx(model, "prova")[:2] == b"PK"
        ok = ok and tools.compare(doc, doc, ("a", "b"))[1] == 0 and tools.qr_png("prova")[:4] == b"\x89PNG"
        # «Riduci il peso» usa quattro librerie compilate: se una manca in un pacchetto, si vede qui
        photo = pymupdf.open()
        side = 600
        noise = bytes((x * 7 + y * 13 + (x * y) % 97) % 256 for y in range(side) for x in range(side) for _ in range(3))
        pix = pymupdf.Pixmap(pymupdf.csRGB, side, side, noise, False)
        photo.new_page(width=200, height=200).insert_image((0, 0, 200, 200), pixmap=pix)
        heavy = photo.tobytes()
        made = squeeze.squeeze(heavy, dataclasses.replace(squeeze.BUILT_IN[0][1], deep=True))[1]
        ok = ok and made["changed"] == 1 and web.address("esempio.it") == "https://esempio.it"
        win.close()
    from . import fontmatch
    arial = fontmatch.find("ArialMT", "Prova", bold=True)
    times = fontmatch.find("TimesNewRomanPS-ItalicMT", "Prova")
    found = "; ".join(f"{m.name} ({m.level})" if m else "-" for m in (arial, times))
    print(f"{APP_NAME} {__version__}: {'ok' if ok else 'ERRORE'}; OCR: "
          f"{', '.join(ocr.languages()) or tr('non installato')}; voce: {speech.backend() or tr('non installata')}; "
          f"caratteri: {len(fontmatch.installed())}, per Arial grassetto e Times corsivo: {found}; "
          f"lingua: {i18n.language()} (il sistema chiede: {', '.join(i18n.wanted()[:4]) or '?'})")
    return 0 if ok else 1


def install_hooks(log: logging.Logger) -> None:
    def report(kind, value, trace) -> None:
        if issubclass(kind, KeyboardInterrupt):
            sys.__excepthook__(kind, value, trace)
            return
        log.critical("errore non gestito", exc_info=(kind, value, trace))
        from PySide6.QtWidgets import QApplication, QMessageBox

        from .paths import log_file
        app = QApplication.instance()
        if app and threading.current_thread() is threading.main_thread() and not app.activeModalWidget():
            QMessageBox.critical(None, tr("Errore inatteso"), tr(
                "Si è verificato un errore. Salva il lavoro con un altro nome per sicurezza.\n\nDettagli in:\n{0}"
            ).format(log_file()))

    sys.excepthook = report
    threading.excepthook = lambda a: log.critical("errore in un thread",
                                                  exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if sys.stdout is None or sys.stderr is None:        # Windows, programma senza console
        sys.stdout = sys.stdout or open(os.devnull, "w", encoding="utf-8")
        sys.stderr = sys.stderr or open(os.devnull, "w", encoding="utf-8")
    if argv[:1] == ["--worker"]:
        from .worker import main as work
        with contextlib.suppress(OSError, AttributeError):
            os.setsid()                 # così «Interrompi» ferma anche i programmi che lanciamo
        return work(argv[1:])
    args = _parse(argv)
    if args.selftest:
        return selftest()

    from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, Qt, QTranslator
    from PySide6.QtGui import QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    from .paths import ASSETS, WINDOWS, setup_logging
    from .settings import Settings
    from .theme import load_fonts, theme

    if getattr(sys, "frozen", False) and sys.platform == "linux":
        # finestre per scegliere i file e tema chiaro/scuro del desktop, senza librerie GTK o KDE al seguito
        os.environ.setdefault("QT_QPA_PLATFORMTHEME", "xdgdesktopportal")
    setup_logging()
    log = logging.getLogger("pergamena")
    install_hooks(log)
    files = [str(Path(f).absolute()) for f in args.files]
    QApplication.setApplicationName("pergamena")
    QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setDesktopFileName(APP_ID)
    if WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)   # icona giusta sulla barra
        ctypes.windll.user32.AllowSetForegroundWindow(-1)       # la finestra già aperta può venire in primo piano

    class Application(QApplication):
        """Su macOS i documenti aperti dal Finder arrivano come eventi, anche prima della finestra."""
        window = None

        def event(self, e) -> bool:
            if e.type() == QEvent.Type.FileOpen and e.file():
                self.window.open_path(e.file()) if self.window else files.append(e.file())
                return True
            return super().event(e)

    app = Application(sys.argv[:1])
    app.setApplicationVersion(__version__)

    # una sola finestra per utente: i file aperti dopo diventano schede
    user = zlib.crc32(str(Path.home()).encode())
    name = f"pergamena-{user}-{os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY') or 'x'}"
    server = None
    if not args.new_window:
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(400):
            sock.write("\n".join(files).encode() + b"\0")
            sock.waitForBytesWritten(1000)
            sock.waitForDisconnected(1500)
            return 0
        QLocalServer.removeServer(name)
        server = QLocalServer()
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(name):
            log.warning("istanza unica non disponibile: %s", server.errorString())

    # i testi di Qt (finestre dei file, pulsanti standard) nella stessa lingua dell'interfaccia; numeri e date
    # secondo le abitudini del sistema, se parla quella lingua
    lang = i18n.language()
    system = QLocale.system()
    QLocale.setDefault(system if system.name().lower().startswith(lang) else QLocale(lang))
    translator = QTranslator(app)
    if translator.load(QLocale(lang), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(ASSETS / "pergamena.svg")))
    app.setAttribute(Qt.ApplicationAttribute.AA_DontShowIconsInMenus, False)
    load_fonts()
    settings = Settings()
    theme.apply(app, settings.get("theme"), settings.get("ui_scale"))
    from .mainwindow import MainWindow
    win = MainWindow(settings)
    win._setting("theme")
    screen = app.primaryScreen().availableGeometry()
    win.resize(min(1360, screen.width() - 40), min(900, screen.height() - 60))
    win.show()

    def incoming() -> None:
        conn = server.nextPendingConnection()

        def read() -> None:
            conn.buffer = getattr(conn, "buffer", b"") + bytes(conn.readAll())
            if conn.buffer.endswith(b"\0"):
                conn.disconnectFromServer()
                for f in filter(None, conn.buffer[:-1].decode(errors="surrogateescape").split("\n")):
                    win.open_path(f)
                win.setWindowState(win.windowState() & ~Qt.WindowState.WindowMinimized)
                win.raise_()
                win.activateWindow()
        conn.readyRead.connect(read)
        if conn.bytesAvailable():
            read()

    if server is not None:
        server.newConnection.connect(incoming)
    log.info("%s %s avviato", APP_NAME, __version__)
    app.window = win
    if not files and settings.get("reopen_session"):
        files = [p for p in settings.session() if os.path.isfile(p)]
    for f in files:
        win.open_path(f)
    return app.exec()
