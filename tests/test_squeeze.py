"""Riduzione del peso: il motore e la finestra."""
import os
from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest

from pergamena import compress, squeeze
from pergamena.settings import Settings
from pergamena.squeeze import Recipe


def settle(ms=40):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(test, seconds=90):
    for _ in range(seconds * 20):
        if test():
            return True
        settle(50)
    return False


def photo(width=1400, height=1000, seed=3):
    """Una «foto»: sfumature morbide e un po' di grana, come quelle vere."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    layers = [128 + 90 * np.sin(x / (40 + 23 * k) + k) * np.cos(y / (55 + 17 * k)) for k in range(3)]
    arr = np.stack(layers, axis=2) + rng.normal(0, 6, (height, width, 3))
    return np.clip(arr, 0, 255).astype(np.uint8)


def with_images(path, *, jpeg_quality=0, drawing=False, mono=False, text=True):
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((50, 60), "Testo che deve restare testo", fontsize=14)
    if drawing:
        arr = np.zeros((900, 1200, 3), np.uint8) + 255
        arr[100:400, 100:700] = (200, 30, 30)
        arr[500:800, 300:1100] = (20, 60, 180)
    else:
        arr = photo()
    pix = pymupdf.Pixmap(pymupdf.csRGB, arr.shape[1], arr.shape[0], arr.tobytes(), False)
    if mono:
        gray = pymupdf.Pixmap(pymupdf.csGRAY, pix)
        page.insert_image((50, 100, 350, 300), stream=gray.tobytes("png"))
    elif jpeg_quality:
        page.insert_image((50, 100, 350, 300), stream=pix.tobytes("jpeg", jpg_quality=jpeg_quality))
    else:
        page.insert_image((50, 100, 350, 300), pixmap=pix)
    doc.save(path, deflate=True)
    doc.close()
    return str(path)


def image_of(data):
    doc = pymupdf.open("pdf", data)
    xref = doc[0].get_images()[0][0]
    return doc, xref, doc.xref_get_key(xref, "Filter")[1], int(doc.xref_get_key(xref, "Width")[1])


def test_photo_gets_smaller_and_text_stays(tmp_path):
    data = Path(with_images(tmp_path / "foto.pdf")).read_bytes()
    out, info = squeeze.squeeze(data, Recipe(color_dpi=150, gray_dpi=150, quality=75))
    doc, xref, flt, width = image_of(out)
    # 1400 pixel su 280 punti sono 360 ppi: scende a 150, cioè 583 pixel, e diventa JPEG
    assert flt == "/DCTDecode" and width == 583 and info["smaller"] and len(out) < len(data) / 8
    assert "Testo che deve restare testo" in doc[0].get_text() and doc[0].get_fonts()
    # la pagina si vede quasi uguale
    a = np.frombuffer(pymupdf.open("pdf", data)[0].get_pixmap(dpi=72).samples, np.uint8).astype(int)
    b = np.frombuffer(doc[0].get_pixmap(dpi=72).samples, np.uint8).astype(int)
    assert np.abs(a - b).mean() < 2.5
    # non riduce ciò che è già sotto la soglia, e non ingrandisce mai
    again, _ = squeeze.squeeze(out, Recipe(color_dpi=300, gray_dpi=300, quality=75))
    assert image_of(again)[3] == 583


def test_light_jpeg_is_not_cooked_twice(tmp_path):
    data = Path(with_images(tmp_path / "leggero.pdf", jpeg_quality=55)).read_bytes()
    doc, xref, _, _ = image_of(data)
    before = pymupdf.Pixmap(doc, xref).samples
    assert 50 <= squeeze.jpeg_quality(doc.xref_stream_raw(xref)) <= 60
    out, _ = squeeze.squeeze(data, Recipe(color_dpi=0, gray_dpi=0, quality=80))
    new, xref, flt, _ = image_of(out)
    assert flt == "/DCTDecode" and pymupdf.Pixmap(new, xref).samples == before        # pixel identici


def test_drawings_stay_lossless_and_black_and_white_is_untouched(tmp_path):
    data = Path(with_images(tmp_path / "disegno.pdf", drawing=True)).read_bytes()
    out, _ = squeeze.squeeze(data, Recipe(color_dpi=150, gray_dpi=150, quality=40))
    doc, xref, flt, width = image_of(out)
    assert flt == "/FlateDecode" and width == 556
    pix = pymupdf.Pixmap(doc, xref)
    assert pix.pixel(200, 120) == (200, 30, 30)                  # il colore pieno resta pieno, senza aloni
    one = pymupdf.open()
    page = one.new_page()
    bits = pymupdf.Pixmap(pymupdf.csGRAY, 800, 800, bytes(np.where(photo(800, 800)[:, :, 0] > 128, 255, 0)
                                                           .astype(np.uint8)), False)
    page.insert_image((0, 0, 200, 200), stream=bits.tobytes("pbm"))
    data = one.tobytes()
    out, _ = squeeze.squeeze(data, Recipe(quality=30, mono_dpi=0))
    assert pymupdf.open("pdf", out)[0].get_pixmap(dpi=288).samples == pymupdf.open("pdf", data)[0].get_pixmap(
        dpi=288).samples


def test_never_bigger_target_and_advice(tmp_path):
    plain = pymupdf.open()
    plain.new_page().insert_text((50, 60), "Solo testo")
    data = plain.tobytes(garbage=4, deflate=True, use_objstms=1)
    out, info = squeeze.squeeze(data, Recipe())
    assert len(out) <= len(data) and (info["smaller"] or out == data)
    assert squeeze.advise(data)["kind"] == "text"
    data = Path(with_images(tmp_path / "foto.pdf")).read_bytes()
    said = squeeze.advise(data)
    assert said["kind"] == "photos" and said["preset"] == "E-mail" and said["dpi"] > 300 and not said["signed"]
    free, _ = squeeze.squeeze(data, Recipe(color_dpi=0, gray_dpi=0, quality=92))
    out, info = squeeze.squeeze(data, Recipe(color_dpi=0, gray_dpi=0, quality=92, target=len(free) // 3))
    assert len(out) <= len(free) // 3 and info["reached"] and info["used"]["quality"] < 92
    out, info = squeeze.squeeze(data, Recipe(target=2000))
    assert not info["reached"] and len(out) < len(data)         # dice che non ci arriva, e dà il minimo sensato
    with pytest.raises(ValueError):
        locked = pymupdf.open("pdf", data)
        squeeze.squeeze(locked.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y"), Recipe())


def test_recipe_words_and_presets():
    assert Recipe.from_dict({"quality": 500, "color_dpi": -3, "boh": 1, "gray": "sì"}).quality == 100
    assert "130 ppi" in dict(squeeze.BUILT_IN)["E-mail"].words() and "entro 5,0 MB" in Recipe(target=5_000_000).words()
    assert squeeze.human(850_000) == "850 KB" and squeeze.human(2_400_000) == "2,4 MB"


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    made = []

    def make(files):
        d = compress.CompressDialog(None, Settings(), [str(f) for f in files])
        made.append(d)
        d.show()
        return d
    yield make
    for d in made:
        d.done(0)
        d.deleteLater()


def column(d, col):
    return [d.list.topLevelItem(k).text(col) for k in range(d.list.topLevelItemCount())]


def test_window_settings_file_by_file(window, tmp_path, monkeypatch):
    a = with_images(tmp_path / "uno.pdf")
    b = with_images(tmp_path / "due.pdf")
    ready, _ = squeeze.squeeze(Path(a).read_bytes(), Recipe(color_dpi=60, gray_dpi=60, quality=30))
    (tmp_path / "testo.pdf").write_bytes(ready)                 # già compresso più di quanto chiederemo
    d = window([a, b, tmp_path / "testo.pdf"])
    assert column(d, 2) == ["calcolo…"] * 3 and not d.ok.isEnabled() and "seguono 3 file su 3" in d.scope.text()
    assert until(lambda: "calcolo…" not in column(d, 2)), column(d, 2)
    assert column(d, 3) == ["comuni: E-mail"] * 3 and column(d, 2)[2] == "già leggero" and "%" in column(d, 2)[0]
    assert "In tutto: da" in d.total.text() and d.ok.isEnabled() and d.ok.text() == "Salva 3 file"
    common = d.items[0].info["after"]
    # un file scelto: il pannello regola solo lui, e l'elenco lo dice a parole
    d.list.topLevelItem(1).setSelected(True)
    assert "solo «due.pdf»" in d.scope.text() and "Consiglio" in d.advice.text()
    d.preset.setCurrentIndex(d.preset.findText("Schermo"))
    d._preset_chosen(d.preset.currentIndex())
    assert column(d, 3)[1].startswith("proprie: Schermo, 96 ppi") and column(d, 3)[0] == "comuni: E-mail"
    assert column(d, 2)[1] == "calcolo…" and column(d, 2)[0] != "calcolo…"      # si ricalcola solo quello
    assert until(lambda: "calcolo…" not in column(d, 2))
    assert d.items[1].info["after"] < common == d.items[0].info["after"]
    # cambiare le comuni non tocca il file con le sue impostazioni
    d.list.clearSelection()
    assert "impostazioni comuni: le seguono 2 file su 3" in d.scope.text()
    d.more.setChecked(True)
    d.quality.setValue(40)
    assert d.preset.currentText() == compress.OWN and column(d, 3)[1].startswith("proprie: Schermo")
    assert column(d, 3)[0] == "comuni: a mano"
    assert until(lambda: "calcolo…" not in column(d, 2) and d.proc is None)
    assert d.items[0].info["after"] < common and d.items[1].info["used"]["quality"] == 60
    # copia e incolla da un file all'altro, poi ritorno alle comuni
    d.list.topLevelItem(1).setSelected(True)
    d._copy()
    d.list.clearSelection()
    d.list.topLevelItem(0).setSelected(True)
    d._paste()
    assert column(d, 3)[0] == column(d, 3)[1]
    d._follow()
    assert column(d, 3)[0] == "comuni: a mano" and d.items[0].own is None
    # peso massimo per un solo file
    d.limit_mb.setValue(.05)
    d.limit.setChecked(True)
    assert "entro 50 KB" in column(d, 3)[0]
    assert until(lambda: "calcolo…" not in column(d, 2) and d.proc is None)
    assert d.items[0].info["after"] <= 50_000 or "oltre il limite" in column(d, 2)[0]
    # salvataggio: accanto agli originali, senza sovrascrivere, e niente copia per chi era già leggero
    d.list.clearSelection()
    before = Path(a).read_bytes()
    d._submit()
    assert sorted(p.name for p in tmp_path.glob("*_compresso.pdf")) == ["due_compresso.pdf", "uno_compresso.pdf"]
    assert Path(a).read_bytes() == before and len(d.made) == 2 and "1 erano già leggeri" in d.state.text()
    assert os.path.getsize(tmp_path / "uno_compresso.pdf") == d.items[0].info["after"]


def test_window_presets_can_be_saved_renamed_deleted_restored(window, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    d = window([with_images(tmp_path / "uno.pdf")])
    names = lambda: [d.preset.itemText(k) for k in range(d.preset.count())]     # noqa: E731
    assert names() == [n for n, _ in squeeze.BUILT_IN] + [compress.OWN]
    d.more.setChecked(True)
    d.color_dpi.setValue(110)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Per la PEC", True))
    d._save_preset()
    assert "Per la PEC" in names() and d.preset.currentText() == "Per la PEC" and d.common_name == "Per la PEC"
    assert dict(compress.presets(Settings()))["Per la PEC"].color_dpi == 110             # resta per la prossima volta
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("PEC", True))
    d._rename_preset()
    assert "PEC" in names() and "Per la PEC" not in names() and d.common_name == "PEC"
    monkeypatch.setattr(compress, "ask", lambda *a, **k: True)
    d.preset.setCurrentIndex(d.preset.findText("Schermo"))
    d._delete_preset()
    assert "Schermo" not in names()
    d._restore_presets()
    assert names()[:5] == [n for n, _ in squeeze.BUILT_IN] and "PEC" in names()
    assert until(lambda: d.proc is None and d.items[0].info)
    view = compress.Compare(d, d.items[0].path, d.items[0].out, "", 1, 1)
    view.resize(900, 700)
    view.show()
    assert until(lambda: view.panes[0].viewport().width() > 200)
    view.fit_page()
    assert view.windowFlags() & Qt.WindowType.WindowMaximizeButtonHint       # si può allargare a tutto schermo
    whole = view.level
    width, _ = view.panes[1].extent()
    assert width <= view.panes[1].viewport().width()                        # adattata: la pagina sta nella metà
    view.set_zoom(8.0)
    left, right = view.panes
    assert view.level == 8 and view.zoom.currentText() == "800%" and right.extent()[0] > 4 * right.viewport().width()
    image = right.picture()                     # si disegna solo il pezzo in vista, non la pagina intera
    assert image is not None and image.width() <= right.viewport().width() * right.viewport().devicePixelRatioF() + 2
    left.verticalScrollBar().setValue(300)
    left.horizontalScrollBar().setValue(120)
    assert (right.horizontalScrollBar().value(), right.verticalScrollBar().value()) == (120, 300)   # stesse coordinate
    spot = right.spot(QPoint(100, 100))
    view.zoom_by(1.25, right, QPoint(100, 100))
    assert all(abs(a - b) < .01 for a, b in zip(spot, right.spot(QPoint(100, 100)), strict=True))   # punto fermo
    QTest.keyClick(left, Qt.Key.Key_Minus)
    QTest.keyClick(left, Qt.Key.Key_Down)
    assert view.level == 8 and left.verticalScrollBar().value() == right.verticalScrollBar().value()
    view.zoom.lineEdit().setText("250")
    view._typed()
    assert view.level == 2.5
    view.set_zoom(1000)
    assert view.level == view.HIGH              # oltre il massimo non si va
    view.fit_page()
    assert abs(view.level - whole) < .01 and not left.horizontalScrollBar().maximum()
    view.done(0)


def test_watched_folder(app, tmp_path):
    from pergamena import watch
    settings = Settings()
    w = watch.Watcher(settings)
    assert not w.active and not w.timer.isActive()              # spenta finché non la accendi
    folder = tmp_path / "arrivi"
    folder.mkdir()
    with pytest.raises(Exception, match="non esiste"):
        w.start(str(tmp_path / "boh"), "E-mail")
    got, lost = [], []
    w.made.connect(lambda *a: got.append(a))
    w.failed.connect(lambda *a: lost.append(a))
    w.start(str(folder), "Schermo")
    assert w.active and w.timer.isActive() and settings.get("watch_on")
    source = Path(with_images(folder / "foto.pdf"))
    (folder / "rotto.pdf").write_bytes(b"niente")
    (folder / "nota.txt").write_text("non mi riguarda")
    before = source.read_bytes()
    w.scan()                                                    # primo sguardo: potrebbe essere ancora in arrivo
    assert w.proc is None
    for _ in range(4):
        w.scan()
        assert until(lambda: w.proc is None)
    made = folder / watch.OUT / "foto.pdf"
    assert made.exists() and made.stat().st_size < len(before) / 5 and source.read_bytes() == before
    assert got and got[0][0] == "foto.pdf" and lost and lost[0][0] == "rotto.pdf"
    assert not (folder / watch.OUT / "rotto.pdf").exists() and "da " in watch.summary(*got[0])
    count = len(got)
    for _ in range(3):                                          # niente lavoro doppio, e il file rotto non si riprova
        w.scan()
        assert until(lambda: w.proc is None)
    assert len(got) == count and len(lost) == 1
    w.stop()
    assert not w.active and not w.timer.isActive() and not settings.get("watch_on")


def test_cmyk_images_get_smaller_and_stay_cmyk(tmp_path):
    """Le immagini in quadricromia si alleggeriscono restando in quadricromia, con lo stesso aspetto."""
    import numpy as np
    side = 900
    y, x = np.mgrid[0:side, 0:side]
    noise = np.random.default_rng(3).normal(0, 6, (side, side, 4))
    ink = np.dstack([x * 255 // side, y * 255 // side, (x + y) * 255 // (2 * side),
                     np.where((x // 90 + y // 90) % 2, 0, 70)]).astype(np.float32) + noise
    pix = pymupdf.Pixmap(pymupdf.csCMYK, side, side, np.clip(ink, 0, 255).astype(np.uint8).tobytes(), False)
    for as_jpeg in (False, True):
        doc = pymupdf.open()
        page = doc.new_page(width=200, height=200)
        xref = page.insert_image(page.rect, pixmap=pix)
        if as_jpeg:
            doc.update_stream(xref, pix.tobytes("jpeg", jpg_quality=96), new=False, compress=False)
            doc.xref_set_key(xref, "Filter", "/DCTDecode")
            doc.xref_set_key(xref, "DecodeParms", "null")
        heavy = doc.tobytes(deflate=True)
        light, info = squeeze.squeeze(heavy, squeeze.BUILT_IN[0][1])
        assert info["changed"] == 1 and len(light) < len(heavy) / 4, as_jpeg
        after = pymupdf.open("pdf", light)
        image = after[0].get_images()[0]
        assert image[5] == "DeviceCMYK" and image[2] < side
        before = np.frombuffer(pymupdf.open("pdf", heavy)[0].get_pixmap(dpi=72).samples, np.uint8).astype(int)
        now = np.frombuffer(after[0].get_pixmap(dpi=72).samples, np.uint8).astype(int)
        assert abs(before - now).mean() < 3, as_jpeg
