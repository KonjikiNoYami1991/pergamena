"""Gli oggetti grafici già nella pagina: trovarli, spostarli, ridimensionarli, ricolorarli, toglierli."""
import pymupdf
import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from pergamena import dialogs, objects
from pergamena.engine import PdfDoc, PdfError

from .test_ui import LEFT, at, drag, settle, win  # noqa: F401


def drawing(path, rotation=0):
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=595)
    page.draw_rect((50, 50, 150, 100), color=(1, 0, 0), fill=(1, 1, 0), width=2)
    page.draw_line((200, 60), (380, 60), color=(0, 0, 1), width=3)
    page.draw_circle((300, 300), 40, color=(0, .5, 0))
    page.insert_text((50, 200), "Testo che resta", fontsize=14)
    page.draw_rect((60, 400, 120, 460), fill=(0, 0, 0), color=None)
    for k in range(3):                                  # un piccolo logo: tre tratti che si toccano
        page.draw_rect((300 + 10 * k, 450, 315 + 10 * k, 480), fill=(.2, .3, .8), color=None)
    page.set_rotation(rotation)
    doc.save(path)
    doc.close()
    return str(path)


def colour(pdf, box):
    """Il colore al centro di un riquadro, sulla pagina come la si vede."""
    pix = pdf.page(0).get_pixmap(dpi=72)
    return pix.pixel(int((box.x0 + box.x1) / 2), int((box.y0 + box.y1) / 2))


def outside(before, after, boxes):
    """Quanti punti sono cambiati fuori dai riquadri dati."""
    bad = 0
    for y in range(0, before.height, 3):
        for x in range(0, before.width, 3):
            if before.pixel(x, y) != after.pixel(x, y) and not any(pymupdf.Point(x, y) in b + (-4, -4, 4, 4)
                                                                   for b in boxes):
                bad += 1
    return bad


@pytest.mark.parametrize("rotation", [0, 90, 180])
def test_objects_are_found_where_they_are_seen(tmp_path, rotation):
    pdf = PdfDoc.open(drawing(tmp_path / "d.pdf", rotation))
    found = objects.objects(pdf, 0)
    assert [o.kind for o in found] == ["path"] * 7
    assert (found[0].fill, found[0].stroke, found[1].fill, found[1].stroke) == (True, True, False, True)
    assert colour(pdf, found[0].bbox) == (255, 255, 0) and colour(pdf, found[3].bbox) == (0, 0, 0)
    assert len(objects.group_of(found, found[5])) == 3 and len(objects.group_of(found, found[0])) == 1


@pytest.mark.parametrize("rotation", [0, 90])
def test_move_resize_delete_touch_nothing_else(tmp_path, rotation):
    pdf = PdfDoc.open(drawing(tmp_path / "d.pdf", rotation))
    start = pdf.page(0).get_pixmap(dpi=72)
    old = objects.objects(pdf, 0)[0].bbox
    objects.move(pdf, 0, [0], 30, 20)
    new = objects.objects(pdf, 0)[0].bbox
    assert tuple(new) == pytest.approx(tuple(old + (30, 20, 30, 20)), abs=.6)
    assert colour(pdf, new) == (255, 255, 0)
    assert outside(start, pdf.page(0).get_pixmap(dpi=72), [old, new]) == 0
    size = len(pdf.doc.xref_stream(pdf.page(0).get_contents()[0]))
    objects.move(pdf, 0, [0], 5, 0)                     # il secondo spostamento riusa lo stesso involucro
    assert len(pdf.doc.xref_stream(pdf.page(0).get_contents()[0])) <= size + 4
    line = objects.objects(pdf, 0)[1].bbox
    long = line.width > line.height
    objects.fit(pdf, 0, [1], line, line + ((0, 0, -90, 0) if long else (0, 0, 0, -90)))
    shorter = objects.objects(pdf, 0)[1].bbox
    assert (shorter.width if long else shorter.height) == pytest.approx(max(line.width, line.height) - 90, abs=1)
    objects.delete(pdf, 0, [4, 5, 6])
    assert len(objects.objects(pdf, 0)) == 4 and "Testo che resta" in pdf.page(0).get_text()
    assert pdf.page(0).get_text("words")[0][4] == "Testo"          # il testo resta testo, non un'immagine
    for _ in range(4):
        pdf.undo()
    after = pdf.page(0).get_pixmap(dpi=72)
    assert after.samples == start.samples and len(objects.objects(pdf, 0)) == 7


def test_colour_and_width_only_where_they_apply(tmp_path):
    pdf = PdfDoc.open(drawing(tmp_path / "d.pdf"))
    found = objects.objects(pdf, 0)
    assert objects.restyle(pdf, 0, [0, 1], fill=(0, 1, 0), stroke=(0, 0, 0), width=6) == 2
    assert colour(pdf, found[0].bbox) == (0, 255, 0)
    line = objects.objects(pdf, 0)[1].bbox
    assert line.height == pytest.approx(6, abs=.6) and colour(pdf, line) == (0, 0, 0)
    with pytest.raises(PdfError):                                   # una linea non ha riempimento
        objects.restyle(pdf, 0, [1], fill=(1, 0, 0))
    pdf.undo()
    assert colour(pdf, found[0].bbox) == (255, 255, 0)


def test_what_cannot_be_done_is_refused_with_words(tmp_path):
    pdf = PdfDoc.open(drawing(tmp_path / "d.pdf"))
    with pytest.raises(PdfError, match="fuori dal foglio"):
        objects.move(pdf, 0, [0], -900, 0)
    with pytest.raises(PdfError, match="Non trovo"):
        objects.delete(pdf, 0, [99])
    assert len(objects.objects(pdf, 0)) == 7 and not pdf.undo_label()


def test_objects_inside_a_page_wide_form_and_shared_forms(tmp_path):
    """Molti programmi mettono l'intera pagina in un modulo, a volte lo stesso per più pagine."""
    src = pymupdf.open(drawing(tmp_path / "s.pdf"))
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=420, height=595).show_pdf_page(pymupdf.Rect(0, 0, 420, 595), src, 0)
    doc.save(tmp_path / "f.pdf")
    pdf = PdfDoc.open(str(tmp_path / "f.pdf"))
    found = objects.objects(pdf, 0)
    assert len(found) == 7 and found[0].chain and colour(pdf, found[0].bbox) == (255, 255, 0)
    other = pdf.page(1).get_pixmap(dpi=72).samples
    objects.move(pdf, 0, [0], 40, 40)
    moved = objects.objects(pdf, 0)[0].bbox
    assert tuple(moved) == pytest.approx(tuple(found[0].bbox + (40, 40, 40, 40)), abs=.6)
    assert colour(pdf, moved) == (255, 255, 0)
    assert pdf.page(1).get_pixmap(dpi=72).samples == other          # l'altra pagina non se ne accorge
    objects.move(pdf, 0, [0], 5, 5)
    assert len(objects.objects(pdf, 0)) == 7


def test_object_tool_with_mouse_and_keyboard(win, tmp_path):  # noqa: F811
    tab = win.open_path(drawing(tmp_path / "d.pdf"))
    v = tab.view
    win.use_tool("object")
    assert win.mode == "edit"
    settle()
    QTest.mouseClick(v.viewport(), LEFT, pos=at(v, 0, 100, 75))
    assert v.picked == (0, (0,)) and "tracciato" in v.accessibleDescription()
    drag(v, at(v, 0, 100, 75), at(v, 0, 130, 95))
    box = objects.objects(tab.pdf, 0)[0].bbox
    assert tuple(box) == pytest.approx((79, 69, 181, 121), abs=2) and v.picked == (0, (0,))
    QTest.mouseClick(v.viewport(), LEFT, Qt.KeyboardModifier.ShiftModifier, at(v, 0, 300, 60))
    assert v.picked == (0, (0, 1))
    QTest.keyClick(v, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    assert objects.objects(tab.pdf, 0)[1].bbox.x0 == pytest.approx(208.5, abs=1)
    QTest.keyClick(v, Qt.Key.Key_Escape)
    assert v.picked is None
    QTest.mouseDClick(v.viewport(), LEFT, pos=at(v, 0, 322, 465))            # il logo intero
    assert v.picked == (0, (4, 5, 6))
    old = v._picked_box()
    r = v._to_view(0, old)
    drag(v, r.bottomRight().toPoint(), (r.bottomRight() + (r.bottomRight() - r.topLeft())).toPoint())
    assert v._picked_box().width == pytest.approx(old.width * 2, rel=.08)
    drag(v, at(v, 0, 20, 330), at(v, 0, 200, 500))      # nel vuoto: prende ciò che contiene
    assert v.picked == (0, (3,))
    QTest.keyClick(v, Qt.Key.Key_Delete)
    assert v.picked is None and len(objects.objects(tab.pdf, 0)) == 6
    win.acts["undo"].trigger()
    settle()
    assert len(objects.objects(tab.pdf, 0)) == 7
    QTest.keyClick(v, Qt.Key.Key_Tab)
    assert v.picked == (0, (0,))
    QTest.keyClick(v, Qt.Key.Key_Tab)
    QTest.keyClick(v, Qt.Key.Key_Tab)
    assert v.picked == (0, (2,))
    win.select_all()
    assert len(v.picked[1]) == 7
    assert "Testo che resta" in tab.pdf.page(0).get_text()


def test_style_window_changes_only_what_is_ticked(win, tmp_path, monkeypatch):  # noqa: F811
    tab = win.open_path(drawing(tmp_path / "d.pdf"))
    v = tab.view
    win.use_tool("object")
    settle()
    v.pick_objects(0, [0, 1])

    def fill(d):
        assert d.fill_on.isEnabled() and not d.fill.isEnabled()
        d.width_on.setChecked(True)
        d.width.setValue(8)
        return True
    monkeypatch.setattr(dialogs.ObjectStyleDialog, "exec", fill)
    win.acts["object_style"].trigger()
    found = objects.objects(tab.pdf, 0)
    assert found[1].bbox.height == pytest.approx(8, abs=.6) and colour(tab.pdf, found[0].bbox) == (255, 255, 0)
    assert v.picked == (0, (0, 1))
    v.pick_objects(0, [5])
    win.acts["object_group"].trigger()
    assert v.picked == (0, (4, 5, 6))
