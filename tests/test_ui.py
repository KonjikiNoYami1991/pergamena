"""Prove sulla finestra vera, con clic e tasti."""
import os
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QEvent, QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit, QMessageBox, QToolButton

from pergamena import dialogs, edit_ops, mainwindow, ocr, reflow, signdialog
from pergamena.engine import PdfDoc, PdfError
from pergamena.settings import Settings
from pergamena.theme import PALETTES, contrast, load_fonts, theme
from tests.conftest import build_pdf, envelope

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def win(app, monkeypatch):
    app.setStyle("Fusion")
    load_fonts()
    settings = Settings()
    theme.apply(app, "light", 100)
    w = mainwindow.MainWindow(settings)
    w.resize(1280, 900)
    w.show()
    errors = []
    monkeypatch.setattr(w, "fail", errors.append)
    for view_fail in ("tell", "ask"):
        monkeypatch.setattr(mainwindow, view_fail, lambda *a, **k: True)
    w.errors = errors
    yield w
    for tab in w.all_tabs():
        tab.view.blocks.cancel()
        tab.pdf.modified = False
    w.close()
    w.deleteLater()
    settle(1)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)     # le finestre vecchie rallenterebbero i temi
    assert not errors, errors


def settle(ms=40):
    loop = QEventLoop()         # QTest.qWait non rilascia il GIL e affama i thread di Python
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def at(view, i, x, y):
    r = view.model_to_view(i, (x, y, x, y))
    return QPoint(round(r.x()), round(r.y()))


def drag(view, a, b):
    vp = view.viewport()
    QTest.mousePress(vp, LEFT, pos=a)
    QTest.mouseMove(vp, (a + b) / 2)
    QTest.mouseMove(vp, b)
    QTest.mouseRelease(vp, LEFT, pos=b)
    settle()


def test_palettes_meet_wcag():
    for name, p in PALETTES.items():
        for fg in ("text", "muted", "accent", "ok", "warn", "bad"):
            for bg in ("bg", "surface", "raised", "tint"):
                assert contrast(getattr(p, fg), getattr(p, bg)) >= 4.5, (name, fg, bg)
        assert contrast(p.on_fill, p.fill) >= 4.5
        assert contrast(p.accent, p.tint) >= 4.5 and contrast(p.text, p.tint) >= 4.5
        for ink, back in p.hues.values():
            assert contrast(ink, back) >= 4.5, (name, ink, back)
        for fg in ("control", "focus"):
            for bg in ("bg", "surface", "raised"):
                assert contrast(getattr(p, fg), getattr(p, bg)) >= 3, (name, fg, bg)


def test_every_button_has_a_name(win, sample):
    from PySide6.QtWidgets import QAbstractButton
    win.open_path(sample)
    bad = [b for b in win.findChildren(QAbstractButton)
           if b.isVisibleTo(win) and not (b.accessibleName() or b.text())
           and "close" not in b.metaObject().className().lower()]
    assert not bad, [(type(b), b.parent()) for b in bad]


def test_targets_are_big_enough(win, sample):
    """WCAG 2.2, 2.5.8: almeno 24 per 24 pixel."""
    from PySide6.QtWidgets import QAbstractButton
    win.open_path(sample)
    for mode, *_ in mainwindow.MODES:
        win.set_mode(mode)
        settle(5)
        small = [(b.text() or b.accessibleName(), b.size()) for b in win.findChildren(QAbstractButton)
                 if b.isVisible() and min(b.width(), b.height()) < 24
                 and "close" not in b.metaObject().className().lower()]
        assert not small, small


def test_home_search_and_dialog_focus(win):
    from pergamena.home import Tool
    seen = []
    win.home.command.disconnect()
    win.home.command.connect(seen.append)
    win.home.find.setText("scala di grìgi")
    shown = [t for t in win.home.findChildren(Tool) if t.isVisible()]
    assert [t.accessibleName() for t in shown] == ["Scala di grigi"]
    QTest.keyClick(win.home.find, Qt.Key.Key_Return)
    assert seen == ["gray"]
    win.home.find.clear()
    d = dialogs.ProtectDialog(win)
    d.show()
    assert d.focusWidget() is d.user
    order, w = [], d.user
    for _ in range(20):
        order.append(w)
        w = w.nextInFocusChain()
        while not (w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.isVisible()):
            w = w.nextInFocusChain()
        if w is d.user:
            break
    assert order[-2:] == [d.cancel, d.ok]
    d.close()


def test_quick_bar(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    settle()
    drag(v, at(v, 0, 51, 106), at(v, 0, 300, 106))
    assert tab.quick.isVisible()
    names = [b.accessibleName() for b in tab.quick.findChildren(QToolButton)]
    assert "Evidenzia testo" in names and "Copia testo" in names
    v.clear_selection()
    assert not tab.quick.isVisible()


def test_modes_themes_scale(win, sample):
    win.open_path(sample)
    for scale in (100, 200):
        win.settings.set("ui_scale", scale)
        for t in (*PALETTES, "system"):
            win.settings.set("theme", t)
        for mode, *_ in mainwindow.MODES:
            win.set_mode(mode)
            settle(5)
            assert win.mode == mode
    win.settings.set("ui_scale", 100)


def test_select_copy_and_quick_highlight(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    settle()
    drag(v, at(v, 0, 51, 106), at(v, 0, 300, 106))
    assert v.selected_text() == "Prima riga con Codice SEGRETO123 dentro"
    win.acts["copy"].trigger()
    assert QApplication.clipboard().text() == v.selected_text()
    win.acts["t:highlight"].trigger()
    assert [a.kind for a in tab.pdf.annots(0)] == ["Highlight"] and win.tool == "select"
    win.acts["undo"].trigger()
    assert not tab.pdf.annots(0)


def test_draw_move_delete(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    win.set_mode("annotate")
    for tool in ("rect", "arrow", "ink"):
        win.use_tool(tool)
        drag(v, at(v, 0, 220, 300), at(v, 0, 320, 360))
    assert sorted(a.kind for a in tab.pdf.annots(0)) == ["Ink", "Line", "Square"]
    win.use_tool("eraser")
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 270, 330))
    assert len(tab.pdf.annots(0)) == 2
    win.acts["undo"].trigger()
    win.acts["undo"].trigger()
    win.acts["undo"].trigger()
    win.use_tool("select")
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 270, 330))
    assert v.selected.kind == "Square"
    old = pymupdf.Rect(v.selected.rect)
    drag(v, at(v, 0, 270, 330), at(v, 0, 290, 380))
    assert v.selected.rect.x0 == pytest.approx(old.x0 + 20, abs=1.5)
    assert v.selected.rect.y0 == pytest.approx(old.y0 + 50, abs=1.5)
    QTest.keyClick(v, Qt.Key.Key_Delete)
    assert not tab.pdf.annots(0)


@pytest.mark.parametrize("rotation", [0, 90])
def test_edit_text_by_click(win, tmp_path, rotation):
    tab = win.open_path(build_pdf(tmp_path / "r.pdf", 1, rotation))
    v = tab.view
    win.set_mode("edit")
    settle()
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 90, 106))
    ed = v.blocks
    assert ed.isVisible() and ed.bar.isVisible() and "SEGRETO123" in ed.text.toPlainText()
    cur = ed.text.document().find("SEGRETO123")
    cur.insertText("corretta")
    QTest.keyClick(ed.text, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    settle()
    assert not ed.isVisible()
    text = tab.pdf.page(0).get_text()
    assert "corretta" in text and "SEGRETO" not in text and "Seconda riga vicina" in text


def test_edit_text_with_keyboard(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    win.set_mode("edit")
    settle()
    v.setFocus()
    QTest.keyClick(v, Qt.Key.Key_Tab)
    first = v._hover[1]
    assert first.text[:20] in v.accessibleDescription()
    QTest.keyClick(v, Qt.Key.Key_Return)
    ed = v.blocks
    assert ed.isVisible() and ed.text.hasFocus()
    QTest.keyClick(ed.text, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(ed.text, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    assert ed.bold.isChecked() != first.style.bold
    QTest.keyClick(ed.text, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    QTest.keyClick(ed.text, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    settle()
    again = next(b for b in reflow.blocks(tab.pdf, 0) if b.text == first.text)
    assert again.style.bold != first.style.bold and again.bbox.y0 > first.bbox.y0
    win.acts["undo"].trigger()
    QTest.keyClick(v, Qt.Key.Key_Tab)
    QTest.keyClick(v, Qt.Key.Key_Return)
    QTest.keyClicks(ed.text, "zzz")
    QTest.keyClick(ed.text, Qt.Key.Key_Escape)
    assert not ed.isVisible() and "zzz" not in tab.pdf.page(0).get_text()


def test_write_new_text(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    win.use_tool("text_new")
    settle()
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 60, 420))
    QTest.keyClicks(v.blocks.text, "Scritto qui")
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 300, 560))
    settle()
    r = tab.pdf.page(0).search_for("Scritto qui")[0]
    assert r.x0 == pytest.approx(60, abs=2) and r.y0 == pytest.approx(420, abs=4)
    assert not v.blocks.isVisible()


def test_find_and_replace(win, sample):
    tab = win.open_path(sample)
    settle()
    win.acts["replace"].trigger()
    settle()
    panel = tab.search
    assert panel.new.isVisible() and panel.field.hasFocus()
    panel.field.setText("riga")
    panel.start()
    settle(200)
    before = len(panel.hits)
    panel.step(1)
    panel.new.setText("frase")
    QTest.mouseClick(panel.one, LEFT)
    settle(200)
    assert len(panel.hits) == before - 1 and panel.current == 1
    assert "Seconda frase" in tab.pdf.page(0).get_text()
    QTest.mouseClick(panel.all, LEFT)
    settle(200)
    assert not panel.hits and not panel.all.isEnabled() and "riga" not in tab.pdf.page(1).get_text()


def test_move_and_resize_image(win, sample):
    tab = win.open_path(sample)
    v = tab.view
    win.use_tool("image")
    assert win.mode == "edit"
    settle()
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 100, 240))
    assert v.selected.xref
    drag(v, at(v, 0, 100, 240), at(v, 0, 200, 300))
    box = edit_ops.image_targets(tab.pdf, 0)[0].bbox
    assert tuple(box) == pytest.approx((150, 260, 270, 340), abs=1.5)
    drag(v, at(v, 0, 270, 340), at(v, 0, 210, 300))
    box = edit_ops.image_targets(tab.pdf, 0)[0].bbox
    assert box.width == pytest.approx(60, abs=2) and box.height == pytest.approx(40, abs=2)
    win._align_image(edit_ops.image_targets(tab.pdf, 0)[0], .5, None)
    box = edit_ops.image_targets(tab.pdf, 0)[0].bbox
    assert (box.x0 + box.x1) / 2 == pytest.approx(210, abs=1)


def test_fill_form_with_keyboard(win, sample):
    pdf = PdfDoc.open(sample)
    pdf.add_field(0, "text", (50, 300, 200, 320), "nome")
    pdf.add_field(0, "check", (50, 330, 64, 344), "accetto")
    pdf.add_field(2, "text", (50, 300, 200, 320), "citta")
    pdf.save()
    tab = win.open_path(sample)
    v = tab.view
    assert tab.banner.isVisible()
    win.set_mode("forms")
    win.acts["next_field"].trigger()
    assert isinstance(v._editor, QLineEdit) and v._editor.accessibleName() == "nome"
    QTest.keyClicks(v._editor, "Maria")
    QTest.keyClick(v._editor, Qt.Key.Key_Tab)
    assert v._editor.accessibleName() == "accetto"
    QTest.keyClick(v._editor, Qt.Key.Key_Space)
    settle()
    QTest.keyClick(v._editor, Qt.Key.Key_Tab)
    settle()
    assert v._editor.accessibleName() == "citta" and v.page == 2
    QTest.keyClicks(v._editor, "Roma")
    win.acts["save"].trigger()
    again = PdfDoc.open(sample)
    values = {w.field_name: w.field_value for i in (0, 2) for w in again.widgets(i)}
    assert values["nome"] == "Maria" and values["citta"] == "Roma" and values["accetto"] not in ("Off", False)


def test_search_and_redact(win, sample):
    tab = win.open_path(sample)
    win.acts["find"].trigger()
    tab.search.field.setText("segreto123")
    tab.search.start()
    settle(150)
    assert len(tab.search.hits) == 3 and tab.view.hit_index == 0
    win.acts["find_next"].trigger()
    assert tab.view.page == 1
    tab.search.mark.click()
    settle(300)
    assert tab.pdf.redaction_count() == 3 and win.mode == "protect"
    win.acts["redact_apply"].trigger()
    win.acts["save"].trigger()
    assert b"SEGRETO" not in b"".join(p.get_text().encode() for p in pymupdf.open(sample))


def test_pages_grid(win, sample):
    tab = win.open_path(sample)
    win.set_mode("pages")
    tab.grid.select_pages([0])
    win.acts["page_right"].trigger()
    assert "numero 1" in tab.pdf.page(1).get_text() and tab.grid.pages() == [1]
    win.acts["page_rotate_r"].trigger()
    assert tab.pdf.page(1).rotation == 90
    tab.grid.select_pages([0, 2])
    win.acts["page_extract"].trigger()
    assert win.tab is not tab and win.pdf.count == 2
    win.tabs.setCurrentIndex(1)
    tab.grid.select_pages([0, 2])
    win.acts["page_delete"].trigger()
    assert tab.pdf.count == 1
    for _ in range(3):
        win.acts["undo"].trigger()
    assert tab.pdf.count == 3 and "numero 1" in tab.pdf.page(0).get_text()


def test_navigation_zoom(win, tmp_path):
    tab = win.open_path(build_pdf(tmp_path / "n.pdf", 12))
    v = tab.view
    settle()
    for _ in range(3):
        QTest.keyClick(v, Qt.Key.Key_Right)
    assert v.page == 3 and win.page_box.value() == 4
    for n in (2, 3, 1):
        win.acts[f"cols{n}"].trigger()
        assert v.page == 3
    win.acts["zoom_in"].trigger()
    v.set_zoom(12)
    for _ in range(400):
        settle(50)
        if v._sharp is not None:
            break
    assert v._sharp is not None          # molto ingrandito: resta nitido
    win.acts["fit_page"].trigger()
    QTest.keyClick(v, Qt.Key.Key_End)
    assert v.page == 11


def test_reader_text(win, sample):
    tab = win.open_path(sample)
    win.acts["reader"].trigger()
    assert "Prima riga con Codice" in tab.reader.text.toPlainText()
    for text, _rects, a, b in tab.reader.items:
        assert tab.reader.text.toPlainText()[a:b] == text


def test_sign_flow(win, sample, tmp_path, p12, monkeypatch):
    out = str(tmp_path / "uscita.pdf")

    def fill(dialog):
        dialog.show()
        dialog.file.edit.setText(p12[0])
        dialog.pin.setText("segreta")
        dialog._submit()
        for _ in range(600):
            settle(50)
            if dialog.proc is None:
                break
        dialog.hide()
        return True

    assert "sign_many" in win.acts
    monkeypatch.setattr(signdialog.SignDialog, "exec", fill)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (out, ""))
    win.open_path(sample)
    win.acts["sign"].trigger()
    assert win.pdf.path == out and win.pdf.signed
    for _ in range(400):
        settle(50)
        if win.tab.banner.isVisible():
            break
    assert "Persona di Prova" in win.tab.banner_text.text()
    assert win.tab.signatures.report.intact


def test_open_p7m(win, sample, tmp_path, p12, monkeypatch):
    path = envelope(tmp_path / "atto.pdf.p7m", Path(sample).read_bytes(), p12[0])
    tab = win.open_path(path)
    assert tab.envelope and tab.pdf.title == "atto.pdf" and tab.pdf.count == 3
    for _ in range(400):
        settle(50)
        if tab.signatures.report:
            break
    assert tab.signatures.report.doc.formato == "CAdES"
    # contenuto che non è un PDF: firme in una finestra, con estrazione
    path = envelope(tmp_path / "nota.txt.p7m", b"testo semplice", p12[0])
    out = tmp_path / "nota.txt"
    monkeypatch.setattr(win, "_ask_save", lambda *a, **k: str(out))
    monkeypatch.setattr(dialogs.SignedFileDialog, "exec", lambda self: True)
    assert win.open_path(path) is None
    assert out.read_bytes() == b"testo semplice"
    for _ in range(400):
        settle(50)
        if not win._verifiers:
            break


@pytest.mark.skipif(not ocr.available(), reason="serve tesseract")
def test_ocr_flow(win, tmp_path, monkeypatch):
    src = pymupdf.open()
    page = src.new_page()
    page.insert_text((60, 100), "Documento scansionato", fontsize=20)
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_image(p.rect, pixmap=page.get_pixmap(dpi=150))
    doc.save(tmp_path / "s.pdf")
    monkeypatch.setattr(dialogs.OcrDialog, "exec", lambda self: True)
    tab = win.open_path(str(tmp_path / "s.pdf"))
    assert "scansione" in tab.banner_text.text()
    win.acts["ocr"].trigger()
    for _ in range(200):
        settle(50)
        if win.job is None:
            break
    assert "Documento scansionato" in tab.pdf.page(0).get_text()


def test_worker_jobs(win, tmp_path, monkeypatch):
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, 1600, 1600, os.urandom(1600 * 1600 * 3), False)
    page.insert_image((50, 50, 300, 300), pixmap=pix)
    doc.save(tmp_path / "grande.pdf")
    win.open_path(str(tmp_path / "grande.pdf"))
    monkeypatch.setattr(dialogs.ImagesDialog, "exec", lambda self: True)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    win.acts["export_images"].trigger()
    for _ in range(200):
        settle(50)
        if win.job is None:
            break
    assert (tmp_path / "grande_1.png").exists()


def test_compress_from_the_open_document(win, tmp_path, monkeypatch):
    from pergamena import compress
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, 1600, 1600, os.urandom(1600 * 1600 * 3), False)
    page.insert_image((50, 50, 300, 300), pixmap=pix)
    doc.save(tmp_path / "grande.pdf")
    win.open_path(str(tmp_path / "grande.pdf"))

    def run(d):
        d.show()
        for _ in range(600):
            settle(50)
            if d.ok.isEnabled():
                break
        d._submit()
        return True
    monkeypatch.setattr(compress.CompressDialog, "exec", run)
    win.acts["compress"].trigger()
    assert os.path.getsize(tmp_path / "grande_compresso.pdf") < os.path.getsize(tmp_path / "grande.pdf") / 4
    assert "Copia leggera salvata" in win.toast.text.text() if hasattr(win, "toast") else True


def test_print_to_pdf(win, sample, tmp_path):
    from PySide6.QtPrintSupport import QPrinter
    win.open_path(sample)
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFileName(str(tmp_path / "stampa.pdf"))
    win.print_pages(printer, [0, 2])
    out = pymupdf.open(tmp_path / "stampa.pdf")
    assert out.page_count == 2
    pix = out[0].get_pixmap()
    assert min(pix.samples) < 60 < 200 < max(pix.samples)


def test_dialogs_open(win, sample):
    """Ogni finestra si apre e si chiude senza errori, anche con interfaccia al 200%."""
    tab = win.open_path(sample)
    seen = []

    def shut():
        w = QApplication.activeModalWidget() or QApplication.activePopupWidget()
        if isinstance(w, QDialog):
            seen.append(type(w).__name__)
            w.reject()

    for name in ("settings", "shortcuts", "about", "properties", "a11y", "protect", "split", "crop", "numbers",
                 "watermark", "palette", "merge", "bookmark", "sign", "overlay", "layout", "booklet", "poster",
                 *(["ocr"] if ocr.languages() else [])):
        QTimer.singleShot(30, shut)
        win.acts[name].trigger()
        settle(10)
    assert len(seen) == (19 if ocr.languages() else 18), seen
    assert not tab.pdf.modified


def test_palette_finds_without_accents(win, sample):
    win.open_path(sample)
    d = dialogs.CommandPalette(win, win.acts.values())
    d.field.setText("proprieta")
    assert d.list.item(0).text().startswith("Proprietà")
    d.field.setText("metadati privacy")
    assert "nascosti" in d.list.item(0).text()


def test_password_retry_and_cancel(win, sample, monkeypatch):
    pdf = PdfDoc.open(sample)
    pdf.protect("aprimi", "capo", -1)
    pdf.save()
    answers = iter(["sbagliata", "aprimi"])
    monkeypatch.setattr(dialogs.TextDialog, "get", classmethod(lambda cls, *a, **k: next(answers)))
    assert win.open_path(sample).pdf.count == 3
    win.close_tab(1)
    monkeypatch.setattr(dialogs.TextDialog, "get", classmethod(lambda cls, *a, **k: None))
    assert win.open_path(sample) is None
    assert QApplication.overrideCursor() is None


def test_close_asks_to_save(win, sample, monkeypatch):
    tab = win.open_path(sample)
    tab.pdf.rotate([0], 90)

    def press(text):
        def go():
            box = QApplication.activeModalWidget()
            assert isinstance(box, QMessageBox)
            next(b for b in box.buttons() if b.text() == text).click()
        QTimer.singleShot(30, go)

    press("Annulla")
    assert not win.close_tab(1) and win.tab is tab
    press("Salva")
    assert win.close_tab(1)
    assert PdfDoc.open(sample).page(0).rotation == 90


def wait_job(win):
    for _ in range(400):
        settle(50)
        if win.job is None:
            return
    raise AssertionError("il lavoro non finisce")


@pytest.mark.parametrize("name, suffix", [("gray", "grigi"), ("raster", "immagini"), ("layout", "impaginato"),
                                          ("compare", "Confronto")])
def test_new_document_jobs(win, sample, tmp_path, monkeypatch, name, suffix):
    monkeypatch.setattr(dialogs.LayoutDialog, "exec", lambda self: True)
    other = build_pdf(tmp_path / "vecchio.pdf", 2)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (other, ""))
    before = Path(sample).read_bytes()
    win.open_path(sample)
    win.acts[name].trigger()
    wait_job(win)
    assert len(win.all_tabs()) == 2 and suffix in win.pdf.title and win.pdf.modified
    assert win.pdf.count == {"layout": 2, "compare": 4}.get(name, 3)
    assert Path(sample).read_bytes() == before


def test_export_jobs(win, sample, tmp_path, monkeypatch):
    win.open_path(sample)
    for name, out in (("export_word", "a.docx"), ("export_word", "a.html"), ("export_word", "a.md"),
                      ("export_tables", "a.xlsx")):
        monkeypatch.setattr(win, "_ask_save", lambda *a, _o=out, **k: str(tmp_path / _o))
        monkeypatch.setattr(dialogs.ConvertDialog, "exec", lambda self, _k=out[2:]: (
            self.kind.setCurrentIndex(self.kind.findData(_k)), self._submit(), self.result())[-1])
        win.acts[name].trigger()
        wait_job(win)
        assert (tmp_path / out).exists() == (name == "export_word"), out
    assert "SEGRETO123" in (tmp_path / "a.md").read_text()
    assert [str(e) for e in win.errors] and "tabelle" in str(win.errors.pop())    # il campione non ne ha


def test_convert_dialog_layout_choice(win):
    d = dialogs.ConvertDialog(win, 3, 0, "docx", "ita", True, "fixed")
    assert d.layout_style() == "fixed" and d.style.isEnabled() and d.style.accessibleName() == "Impaginazione"
    assert "caselle" in d.how.text()
    d.kind.setCurrentIndex(d.kind.findData("xlsx"))         # per le tabelle non c'è niente da scegliere
    assert not d.style.isEnabled() and d.layout_style() == "auto"
    d.kind.setCurrentIndex(d.kind.findData("odt"))
    d.style.setCurrentIndex(d.style.findData("flow"))
    assert d.layout_style() == "flow" and "scorre" in d.how.text()


def test_home_tools_and_missing_programs(win, sample, monkeypatch):
    from pergamena.home import Home
    names = [n for _, _, items in Home.TOOLS for n, *_ in items]
    assert all(n in win.acts for n in names)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (sample, ""))
    ran = []
    win.acts["numbers"].triggered.disconnect()
    win.acts["numbers"].triggered.connect(lambda: ran.append(win.pdf.path))
    win.home.command.emit("numbers")
    assert ran == [sample]
    told = []
    monkeypatch.setattr(mainwindow, "tell", lambda _w, title, text: told.append(text))
    monkeypatch.setattr(mainwindow.paths, "find", lambda _n: None)
    win.acts["pdfa"].trigger()
    win.open_path("/tmp/qualcosa.docx")
    assert "ghostscript" in told[0].lower() and "libreoffice" in told[1].lower()


def test_generated_password(win):
    d = dialogs.ProtectDialog(win)
    d._generate()
    d.check()
    assert len(d.values()[0]) == 23 and d.values()[0] == d.again.text()


# ---------------------------------------------------------------- strumenti nuovi
def paper(win, pages=3):
    doc = pymupdf.open()
    for n in range(pages):
        doc.new_page(width=600, height=800).insert_text((72, 72), f"Capitolo {n + 1} con parole")
    tab = win._add_new(doc.tobytes(), "prova.pdf")
    settle(120)
    return tab, tab.view, tab.pdf


def test_back_and_forward(win):
    tab, view, _ = paper(win, 9)
    view.go_to(6)
    assert win.acts["back"].isEnabled() and not win.acts["forward"].isEnabled()
    win.acts["back"].trigger()
    assert view.page == 0
    win.acts["forward"].trigger()
    assert view.page == 6


def test_two_taps_instead_of_dragging(win):
    """WCAG 2.5.7: tutto ciò che si trascina si fa anche con due tocchi."""
    tab, view, pdf = paper(win)
    vp = view.viewport()
    win.use_tool("rect")
    a, b = at(view, 0, 100, 150), at(view, 0, 220, 240)
    QTest.mouseClick(vp, LEFT, pos=a)
    QTest.mouseMove(vp, b)
    QTest.mouseClick(vp, LEFT, pos=b)
    box, = pdf.annots(0)
    assert box.kind == "Square" and abs(box.rect.width - 120) < 8
    win.use_tool("polygon")
    for x, y in ((300, 150), (400, 150), (400, 250)):
        QTest.mouseClick(vp, LEFT, pos=at(view, 0, x, y))
        settle(5)
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert [a.kind for a in pdf.annots(0)] == ["Square", "Polygon"]
    win.use_tool("line")
    QTest.mouseClick(vp, LEFT, pos=a)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert not view._drag and len(pdf.annots(0)) == 2


def test_draw_with_the_keyboard(win):
    tab, view, pdf = paper(win)
    win.use_tool("measure")
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Left)
    QTest.keyClick(view, Qt.Key.Key_Return)
    for _ in range(10):
        QTest.keyClick(view, Qt.Key.Key_Down)
    QTest.keyClick(view, Qt.Key.Key_Return)
    a, = pdf.annots(0)
    assert a.kind == "Line" and a.text.endswith(" cm")
    win.use_tool("check")
    QTest.keyClick(view, Qt.Key.Key_Up)
    QTest.keyClick(view, Qt.Key.Key_Return)
    assert pdf.annots(0)[-1].kind == "Ink"


def test_comments_panel(win, monkeypatch):
    tab, view, pdf = paper(win)
    pdf.add_note(0, (100, 100), "controllare", (1, .8, 0), "Ada")
    pdf.add_note(1, (100, 100), "ok così", (1, .8, 0), "Ugo")
    monkeypatch.setattr(dialogs.TextDialog, "get", classmethod(lambda cls, *a, **k: "già fatto"))
    panel = tab.comments
    win.panel("comments")
    panel.list.setCurrentRow(0)
    panel.reply.click()
    panel.refresh()
    assert "già fatto" in panel.list.item(0).text()
    panel.list.setCurrentRow(0)
    panel.state.click()
    settle(300)
    panel.show_.setCurrentIndex(panel.show_.findData("open"))
    assert panel.list.count() == 1 and "Ugo" in panel.list.item(0).text()
    panel.show_.setCurrentIndex(0)
    panel.find.setText("fatto")
    assert panel.list.count() == 1 and "✓" in panel.list.item(0).text()


def test_bookmarks_panel(win):
    tab, view, pdf = paper(win)
    for n in range(3):
        pdf.add_bookmark(f"S{n}", n)
    win.panel("toc")
    settle(300)
    tree = tab.toc.tree
    tree.setFocus()
    tree.setCurrentItem(tree.topLevelItem(1))
    tab.toc.changes[4].trigger()        # dentro il precedente
    assert [t[0] for t in pdf.toc()] == [1, 2, 1] and tab.toc.index() == 1
    QTest.keyClick(tree, Qt.Key.Key_Delete)
    assert [t[1] for t in pdf.toc()] == ["S0", "S2"]


def test_seal_dialog_and_placing(win, monkeypatch):
    tab, view, pdf = paper(win)

    def fill(self):
        self.text.setText("Anna B.")
        self.keep.setChecked(True)
        self.check()
        return True
    monkeypatch.setattr(mainwindow.SealDialog, "exec", fill)
    win.acts["seal"].trigger()
    assert win.tool == "seal"
    QTest.mouseClick(view.viewport(), LEFT, pos=at(view, 0, 300, 400))
    settle()
    a, = pdf.annots(0)
    assert a.subject == "Firma" and win.tool == "select" and view.selected.xref == a.xref
    c = (a.rect.tl + a.rect.br) / 2
    assert abs(c.x - 300) < 3 and abs(c.y - 400) < 3
    monkeypatch.setattr(mainwindow.SealDialog, "exec", lambda self: pytest.fail("la firma era ricordata"))
    win.acts["seal"].trigger()
    assert win.tool == "seal"
    win.settings.set_seal("Firma", None)


def test_snapshot_link_and_second_view(win, monkeypatch):
    tab, view, pdf = paper(win)
    win.use_tool("snapshot")
    drag(view, at(view, 0, 60, 50), at(view, 0, 260, 90))
    image = QApplication.clipboard().image()
    assert image.width() > 600
    monkeypatch.setattr(dialogs.LinkDialog, "exec", lambda self: self.page.setValue(3) or True)
    win.use_tool("link")
    drag(view, at(view, 0, 60, 50), at(view, 0, 260, 90))
    assert pdf.links(0)[0]["page"] == 2
    win.use_tool("hand")
    QTest.mouseClick(view.viewport(), LEFT, pos=at(view, 0, 100, 70))
    assert view.page == 2
    win.acts["split_view"].trigger()
    settle(100)
    assert tab.second.isVisible() and tab.second.width() > 200
    tab.second.go_to(0)
    pdf.add_note(0, (100, 100), "x", (1, .8, 0))
    win.acts["split_view"].trigger()
    assert not tab.second.isVisible()


def test_open_invoice(win, tmp_path):
    from tests.test_marks import INVOICE
    path = tmp_path / "IT01.xml"
    path.write_text(INVOICE, encoding="utf-8")
    tab = win.open_path(str(path))
    assert "Nota di credito" in "".join(c.c for c in tab.pdf.chars(0)) and not tab.envelope


def wait(check, seconds=60):
    for _ in range(seconds * 10):
        if check():
            return
        settle(100)
    raise AssertionError("tempo scaduto")


def test_batch_and_folder_search(win, tmp_path):
    from pergamena.batch import BatchDialog, FindDialog
    build_pdf(str(tmp_path / "uno.pdf"))
    (tmp_path / "rotto.pdf").write_bytes(b"niente")
    out = tmp_path / "esito"
    out.mkdir()
    d = BatchDialog(win, "ita")
    d.job.setCurrentIndex(d.job.findData("lock"))
    d.password.setText("segreto")
    d.add([str(tmp_path / "rotto.pdf"), str(tmp_path / "uno.pdf"), str(tmp_path / "no.txt")])
    assert d.list.count() == 2
    d.begin(str(out))
    wait(lambda: d.stage != "run")
    assert d.bad == 1 and d.ok.text() == "Riprova 1 file" and "✕ rotto.pdf" in d.list.item(0).text()
    locked = pymupdf.open(out / "uno_protetto.pdf")
    assert locked.needs_pass and locked.authenticate("segreto")
    d.close()
    word = pymupdf.open(tmp_path / "uno.pdf")[0].get_text().split()[0]
    f = FindDialog(win, str(tmp_path))
    f.needle.setText(word.upper())
    f._submit()
    wait(lambda: f.proc is None)
    assert f.list.count() >= 1 and "2 file non" in f.state.text()
    f.close()


def test_many_files_every_job(win, tmp_path, p12, monkeypatch):
    from pergamena import signing
    from pergamena.batch import BatchDialog
    root = tmp_path / "pratiche"
    (root / "vecchie" / "2024").mkdir(parents=True)
    (root / ".nascosta").mkdir()
    build_pdf(str(root / "uno.pdf"))
    build_pdf(str(root / "vecchie" / "due.pdf"), pages=5)
    build_pdf(str(root / "vecchie" / "2024" / "tre.pdf"))
    build_pdf(str(root / ".nascosta" / "no.pdf"))
    (root / "appunti.txt").write_text("non è un PDF")
    assert len(BatchDialog.inside(str(root), False)) == 2
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(root))

    def run(key, **fields):
        d = BatchDialog(win, "ita", win.settings)
        d.job.setCurrentIndex(d.job.findData(key))
        d._add_folder()                                         # sottocartelle comprese, niente cartelle nascoste
        assert d.paths() and not any(".nascosta" in p for p in d.paths())
        for name, value in fields.items():
            w = getattr(d, name)
            w.setText(value) if hasattr(w, "setText") else w.setValue(value) if hasattr(w, "setValue") \
                else w.setCurrentIndex(w.findData(value))
        return d

    def go(d, folder=None):
        d.begin(folder)
        wait(lambda: d.stage != "run")
        return [d.list.item(k).text() for k in range(d.list.count())]

    # numeri di pagina accanto agli originali, con il suffisso: niente viene sovrascritto, nemmeno la seconda volta
    d = run("numbers", place="same")
    assert [Path(p).name for p in d.paths()] == ["uno.pdf", "due.pdf", "tre.pdf"]
    assert d.suffix.text() == "_numerato" and d.corner.isVisibleTo(d) and not d.password.isVisibleTo(d)
    before = (root / "uno.pdf").read_bytes()
    assert all(t.startswith("✓") for t in go(d)) and d.stage == "done"
    made = root / "vecchie" / "due_numerato.pdf"
    assert "5 di 5" in pymupdf.open(made)[4].get_text() and (root / "uno.pdf").read_bytes() == before
    d.close()
    for extra in (root / "uno_numerato.pdf", root / "vecchie" / "2024" / "tre_numerato.pdf"):
        extra.unlink()
    d = run("mark", place="same", suffix="_numerato", text="RISERVATO")
    d.list.takeItem(2)                                          # il file numerato di prima resta dov'è
    assert "✓ due.pdf: due_numerato (2).pdf" in go(d)
    assert "RISERVATO" in pymupdf.open(root / "vecchie" / "due_numerato (2).pdf")[0].get_text()
    d.close()
    for extra in root.rglob("*_numerato*.pdf"):
        extra.unlink()
    # dividere: ogni file nelle sue parti
    out = tmp_path / "esito"
    out.mkdir()
    d = run("split", every=2)
    assert "✓ due.pdf: 3 file" in go(d, out)
    assert sorted(p.name for p in out.glob("due_*")) == ["due_1-2.pdf", "due_3-4.pdf", "due_5.pdf"]
    d.close()
    # unire nell'ordine dell'elenco
    d = run("merge", name="Tutto")
    d.list.setCurrentRow(2)
    d._move(-2)
    d._move(-1)
    assert [Path(p).name for p in d.paths()] == ["tre.pdf", "uno.pdf", "due.pdf"]
    go(d, out)
    assert len(pymupdf.open(out / "Tutto.pdf")) == 11 and "Uniti 3 file in Tutto.pdf" in d.state.text()
    d.close()
    # un file rotto non ferma gli altri; poi si riprova solo quello
    d = run("gray")
    (root / "rotto.pdf").write_bytes(b"niente")
    d.add([str(root / "rotto.pdf")])
    said = go(d, out)
    assert said[3].startswith("✕ rotto.pdf") and d.stage == "retry" and d.ok.text() == "Riprova 1 file"
    assert "3 riusciti, 1 no" in d.state.text() and "rotto.pdf" in d.summary() and d.summary().count("\r\n") == 5
    build_pdf(str(root / "rotto.pdf"))
    d._submit()
    wait(lambda: d.stage != "run")
    assert d.stage == "done" and d.total == 1 and len(list(out.glob("*_grigio.pdf"))) == 4
    d.close()
    (root / "rotto.pdf").unlink()
    # controllo delle firme: un esito in parole per ogni file
    signing.sign_file(str(root / "uno.pdf"), str(tmp_path / "firmato.pdf"), p12[0], "segreta")
    win.settings.set_trusted_certs([p12[1]])
    d = run("verify")
    assert not d.place.isVisibleTo(d)
    d.add([str(tmp_path / "firmato.pdf")])
    said = go(d)
    assert said[0].startswith("– uno.pdf: nessuna firma") and "Persona di Prova" in said[3], said
    assert said[3].startswith("✓ firmato.pdf: firme valide")
    d.close()
    # firmare: l'elenco passa alla finestra della firma
    d = run("sign")
    d._submit()
    assert len(d.sign_files) == 4 and d.result() == QDialog.DialogCode.Accepted


def test_many_files_print(win, tmp_path, monkeypatch):
    from PySide6.QtPrintSupport import QPrintDialog, QPrinter

    from pergamena.batch import BatchDialog
    build_pdf(str(tmp_path / "a.pdf"))
    (tmp_path / "b.pdf").write_bytes(b"niente")
    target = tmp_path / "stampa.pdf"

    def chosen(dialog):
        dialog.printer().setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        dialog.printer().setOutputFileName(str(target))
        return True
    monkeypatch.setattr(QPrintDialog, "exec", chosen)
    d = BatchDialog(win, "ita", win.settings)
    d.job.setCurrentIndex(d.job.findData("print"))
    d.add([str(tmp_path / "a.pdf"), str(tmp_path / "b.pdf")])
    d._submit()
    wait(lambda: d.stage != "run")
    assert d.list.item(0).text() == "✓ a.pdf: inviato alla stampante" and d.list.item(1).text().startswith("✕ b.pdf")
    assert len(pymupdf.open(target)) == 3
    d.close()


def test_watched_folder_is_visible_while_on(win, tmp_path, monkeypatch):
    from pergamena import watch
    assert not win.watch_chip.isVisible()

    def turn(on):
        def fill(d):
            d.folder.setText(str(tmp_path))
            d.on.setChecked(on)
            d._submit()
            return d.result()
        monkeypatch.setattr(watch.WatchDialog, "exec", fill)
        win.acts["watch_folder"].trigger()
    turn(True)
    assert win.watch_chip.isVisible() and tmp_path.name in win.watch_chip.text() and win.watcher.timer.isActive()
    assert "Cartella sorvegliata accesa" in win.watch_chip.accessibleName()
    turn(False)
    assert not win.watch_chip.isVisible() and not win.watcher.timer.isActive()


CHROMIUM = next((p for p in ("/opt/pw-browsers/chromium", "/usr/bin/chromium", "/usr/bin/google-chrome")
                 if os.path.exists(p)), "")


@pytest.mark.skipif(not CHROMIUM, reason="serve un browser della famiglia di Chrome")
def test_web_page_to_pdf(win, tmp_path, monkeypatch):
    from pergamena import web
    monkeypatch.setenv("PERGAMENA_BROWSER", CHROMIUM)
    monkeypatch.setenv("PERGAMENA_BROWSER_NO_SANDBOX", "1")
    page = tmp_path / "orari.html"
    page.write_text("<html><head><title>Orari: biblioteca/2026</title></head><body><h1>Orari</h1>"
                    "<a href='https://www.esempio.it/'>collegamento</a>"
                    "<script>document.body.insertAdjacentHTML('beforeend', '<p>Scritto dopo</p>')</script>"
                    "</body></html>",
                    encoding="utf-8")

    def fill(d):
        d.url.setText(str(page))
        d._submit()
        return d.result()
    monkeypatch.setattr(dialogs.WebDialog, "exec", fill)
    win.acts["web_to_pdf"].trigger()
    wait_job(win)
    text = win.pdf.doc[0].get_text()
    assert "Orari" in text and "Scritto dopo" in text and win.pdf.title == "Orari biblioteca 2026.pdf"
    assert win.pdf.doc[0].get_links()[0]["uri"].startswith("https://www.esempio.it")
    # indirizzi: solo pagine web, niente che il browser possa prendere per un comando
    assert web.address("www.esempio.it/a?b=1") == "https://www.esempio.it/a?b=1"
    for bad in ("", "--remote-debugging-port=9222 x", "ftp://esempio.it/x", "https://"):
        with pytest.raises(PdfError):
            web.address(bad)
    monkeypatch.setenv("PERGAMENA_BROWSER", str(tmp_path / "non-c-e"))
    assert web.browser() is None
    d = dialogs.WebDialog(win, "https://www.esempio.it")
    d._submit()
    assert "Chrome, Edge" in d.error.text() and "Salva come PDF" in d.error.text()


def test_calculated_field_from_the_window(win, sample, monkeypatch):
    pdf = PdfDoc.open(sample)
    for k, name in enumerate(("a", "b", "somma")):
        pdf.add_field(0, "text", (50, 300 + 30 * k, 200, 320 + 30 * k), name)
    pdf.save()
    win.open_path(sample)

    def fill(d):
        d.target.setCurrentIndex(2)
        d.op.setCurrentIndex(d.op.findData("SUM"))
        d._submit()
        assert d.error.isVisibleTo(d) and "Spunta" in d.error.text()
        for k in range(d.sources.count()):
            d.sources.item(k).setCheckState(Qt.CheckState.Checked)
        d._submit()
        return d.result()
    monkeypatch.setattr(dialogs.CalcDialog, "exec", fill)
    win.acts["calc_field"].trigger()
    settle()
    ws = {x.field_name: x.xref for x in win.pdf.widgets(0)}
    win.pdf.set_field(0, ws["a"], "2,5")
    win.pdf.set_field(0, ws["b"], "3")
    assert next(x.field_value for x in win.pdf.widgets(0) if x.field_name == "somma") == "5.5"
    d = dialogs.CalcDialog(win, win.pdf, [(n, 0, x, n) for n, x in ws.items()])
    d.target.setCurrentIndex(2)
    assert d.op.currentData() == "SUM" and d.values()[3] == ["a", "b"]
    win.acts["undo"].trigger()
    win.acts["undo"].trigger()
    win.acts["undo"].trigger()
    assert win.pdf.calculation(ws["somma"]) is None


def test_bookmarks_from_titles(win):
    doc = pymupdf.open()
    for n in range(2):
        page = doc.new_page()
        page.insert_text((72, 80), f"Parte {n + 1}", fontsize=20, fontname="hebo")
        for k in range(12):
            page.insert_text((72, 120 + 14 * k), "Testo normale che riempie la riga del documento di prova.")
    tab = win._add_new(doc.tobytes(), "t.pdf")
    win.bookmarks_from_titles()
    wait(lambda: win.job is None)
    assert [t[1] for t in tab.pdf.toc()] == ["Parte 1", "Parte 2"]


def test_reopen_closed(win, tmp_path):
    path = tmp_path / "x.pdf"
    build_pdf(str(path))
    win.open_path(str(path))
    win.close_tab(win.tabs.currentIndex())
    assert not win.all_tabs()
    win.acts["reopen"].trigger()
    assert len(win.all_tabs()) == 1
