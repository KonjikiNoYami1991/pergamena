"""Prepara una pagina scansionata o fotografata prima del riconoscimento del testo.

Tesseract legge bene una pagina dritta, illuminata in modo uniforme e pulita; sbaglia quasi tutto su una
pagina storta di dieci gradi, capovolta o in ombra. Qui la pagina viene raddrizzata, girata dal verso giusto
e liberata da ombre e carta colorata. Ogni passo tiene il conto della trasformazione, così il testo
invisibile torna esattamente sopra le parole della pagina originale.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pymupdf

from .i18n import tr

DPI = 300
SMALL = 75          # per stimare l'angolo basta un'immagine piccola
REACH = 20          # gradi di pendenza cercati, in più e in meno
PROBE = 1100        # lato, in punti immagine, del ritaglio con cui si controlla il verso


@dataclass
class Prepared:
    image: bytes                # PGM a toni di grigio
    matrix: pymupdf.Matrix      # dalle coordinate della pagina ai punti dell'immagine
    angle: float                # rotazione applicata, in gradi
    notes: tuple[str, ...]      # che cosa è stato fatto, per il registro e per le prove


def _array(pix: pymupdf.Pixmap) -> np.ndarray:
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def _window(a: np.ndarray, k: int, pick) -> np.ndarray:
    """Massimo o minimo su una finestra quadrata di lato k, un asse alla volta."""
    from numpy.lib.stride_tricks import sliding_window_view
    half = k // 2
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (half, k - 1 - half)
        a = pick(sliding_window_view(np.pad(a, pad, mode="edge"), k, axis=axis), axis=-1)
    return a


def _blur(a: np.ndarray, k: int) -> np.ndarray:
    """Media su una finestra di lato k, fatta due volte: abbastanza vicina a una sfocatura morbida."""
    a = a.astype(np.float32)
    half = k // 2
    for _ in range(2):
        for axis in (0, 1):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (half + 1, k - 1 - half)
            total = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
            a = ((total.take(range(k, total.shape[axis]), axis=axis)
                  - total.take(range(0, total.shape[axis] - k), axis=axis)) / k).astype(np.float32)
    return a


def _resize(a: np.ndarray, width: int, height: int) -> np.ndarray:
    pix = pymupdf.Pixmap(pymupdf.csGRAY, a.shape[1], a.shape[0], a.tobytes(), False)
    return _array(pymupdf.Pixmap(pix, width, height, None))


def flatten(gray: np.ndarray) -> np.ndarray:
    """Toglie ombre, pieghe scure e carta colorata: ogni punto viene diviso per lo sfondo che ha intorno."""
    h, w = gray.shape
    if h < 64 or w < 64:
        return gray
    small = _resize(gray, max(16, w // 4), max(16, h // 4))
    side = max(9, min(small.shape) // 30 | 1)
    # la carta è ciò che resta cancellando i tratti scuri più sottili della finestra, cioè il testo
    paper = _window(_window(small, side, np.max), side, np.min)
    # La luce cambia piano, un riquadro colorato ha bordi netti: si guarda la carta a grandi tasselli e ogni
    # tassello prende il più chiaro dei vicini. Un'ombra resta, una fascia scura con il titolo dentro no.
    tile = max(8, min(small.shape) // 20)
    rows, cols = -(-paper.shape[0] // tile), -(-paper.shape[1] // tile)
    padded = np.pad(paper, ((0, rows * tile - paper.shape[0]), (0, cols * tile - paper.shape[1])), mode="edge")
    tiles = padded.reshape(rows, tile, cols, tile).transpose(0, 2, 1, 3).reshape(rows, cols, -1)
    grid = _window(np.percentile(tiles, 90, axis=2).astype(np.uint8), 3, np.max)
    back = _resize(grid, cols * tile * 4, rows * tile * 4)[:h, :w]
    if back.shape != gray.shape:
        back = _resize(back, w, h)
    back = np.maximum(back.astype(np.float32), 1.0)
    value = gray.astype(np.float32)
    out = value * (255.0 / np.maximum(back, 1.0))
    # su fondo scuro il testo è più chiaro di ciò che ha intorno: lì diventa nero su bianco
    light = (back < 128) & (value > back)
    out[light] = 255.0 - (value[light] - back[light]) * (255.0 / (255.0 - back[light]))
    return np.clip(out, 0, 255).astype(np.uint8)


def _threshold(gray: np.ndarray) -> int:
    """Soglia di Otsu: separa l'inchiostro dalla carta anche quando il testo è sbiadito."""
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    total = hist.sum()
    levels = np.arange(256)
    weight = np.cumsum(hist)
    mean = np.cumsum(hist * levels)
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (mean[-1] * weight - mean * total) ** 2 / (weight * (total - weight))
    return int(np.nanargmax(between))


def _ink(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """I punti dei tratti sottili, cioè del testo. Bordi dello scanner, tavoli e fotografie non contano:
    sono macchie larghe, e i loro margini dritti farebbero credere storta una pagina che non lo è."""
    strokes = _window(_window(gray, 7, np.max), 7, np.min).astype(np.int16) - gray
    if strokes.max() < 12:
        return np.empty(0), np.empty(0)
    level = max(10, _threshold(np.clip(strokes, 0, 255).astype(np.uint8)))
    ys, xs = np.nonzero(strokes > level)
    if len(ys) > 60_000:
        keep = np.linspace(0, len(ys) - 1, 60_000).astype(np.int64)
        ys, xs = ys[keep], xs[keep]
    return ys.astype(np.float32), xs.astype(np.float32)


def _sharpness(ys: np.ndarray, xs: np.ndarray, degrees: float) -> float:
    """Quanto sono nette le righe se la pagina fosse girata di tanti gradi: alto quando il testo è dritto."""
    a = math.radians(degrees)
    rows = ys * math.cos(a) - xs * math.sin(a)
    counts = np.bincount((rows - rows.min()).astype(np.int64)).astype(np.float64)
    return float(((counts[1:] - counts[:-1]) ** 2).sum())


def skew(gray: np.ndarray) -> float:
    """Gradi di cui girare la pagina, in senso orario sullo schermo, per avere le righe orizzontali.

    Vale anche per le pagine coricate su un fianco: allora l'angolo è vicino a 90."""
    ys, xs = _ink(gray)
    if len(ys) < 400:
        return 0.0
    best = {}
    for family, (a, b) in ((0, (ys, xs)), (90, (xs, -ys))):
        top = max((_sharpness(a, b, d), d) for d in range(-REACH, REACH + 1))
        for step, span in ((.2, 1.0), (.05, .2)):
            centre = top[1]
            top = max((_sharpness(a, b, centre + k * step), centre + k * step)
                      for k in range(-round(span / step), round(span / step) + 1))
        best[family] = top
    family = 90 if best[90][0] > 1.6 * best[0][0] else 0
    value, degrees = best[family]
    # se raddrizzare non rende le righe sensibilmente più nette, la pagina resta com'è
    still = _sharpness(ys, xs, 0) if family == 0 else 0.0
    if family == 0 and (abs(degrees) < .15 or value < 1.15 * still):
        return 0.0
    # la pendenza misurata è quella delle righe: la pagina va girata del contrario
    return float(family - degrees)


def despeckle(gray: np.ndarray) -> np.ndarray:
    """Toglie i puntini isolati dei fax e delle fotocopie, che diventerebbero virgole e apostrofi."""
    dark = gray < 128
    pad = np.pad(dark, 1)
    h, w = dark.shape
    near = sum(pad[1 + dy:1 + dy + h, 1 + dx:1 + dx + w].astype(np.uint8)
               for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
    alone = dark & (near <= 1)
    if alone.sum() < max(200, dark.sum() // 400):      # una pagina normale non va toccata
        return gray
    out = gray.copy()
    out[alone] = 255
    return out


def _render(page: pymupdf.Page, dpi: int, degrees: float = 0.0) -> tuple[np.ndarray, pymupdf.Matrix]:
    zoom = dpi / 72
    matrix = pymupdf.Matrix(zoom, zoom).prerotate(degrees)
    pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csGRAY, alpha=False)
    return _array(pix), matrix * pymupdf.Matrix(1, 0, 0, 1, -pix.x, -pix.y)


def _crop(gray: np.ndarray) -> np.ndarray:
    """Il ritaglio più ricco di testo, per decidere in fretta se la pagina è capovolta."""
    h, w = gray.shape
    if h <= PROBE and w <= PROBE:
        return gray
    step = 16
    dark = (gray[::step, ::step] < 128).astype(np.float32)
    box_h, box_w = min(dark.shape[0], PROBE // step), min(dark.shape[1], PROBE // step)
    total = np.pad(dark.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    sums = total[box_h:, box_w:] - total[:-box_h, box_w:] - total[box_h:, :-box_w] + total[:-box_h, :-box_w]
    y, x = np.unravel_index(int(sums.argmax()), sums.shape)
    return gray[y * step:y * step + PROBE, x * step:x * step + PROBE]


def image(gray: np.ndarray) -> bytes:
    """PGM, senza compressione: Tesseract lo legge subito, e comprimere costerebbe più del riconoscimento."""
    return b"P5\n%d %d\n255\n" % (gray.shape[1], gray.shape[0]) + gray.tobytes()


@dataclass
class Capture:
    """La pagina disegnata già dritta: è la sola parte che tocca il documento, quindi resta nel filo principale."""
    gray: np.ndarray
    matrix: pymupdf.Matrix
    angle: float


def capture(page: pymupdf.Page, dpi: int = DPI) -> Capture:
    degrees = skew(_render(page, SMALL)[0])
    gray, matrix = _render(page, dpi, degrees)
    return Capture(gray, matrix, degrees)


def finish(shot: Capture, confidence=None) -> Prepared:
    """`confidence(immagine)` dice da 0 a 100 quanto Tesseract si fida di ciò che legge: serve per il verso."""
    gray, matrix, degrees = shot.gray, shot.matrix, shot.angle
    notes = [tr("raddrizzata di {0:.1f} gradi").format(degrees)] if degrees else []
    flat = flatten(gray)
    if float(np.abs(flat.astype(np.int16) - gray).mean()) >= 6:
        notes.append(tr("ombre tolte"))
    clean = despeckle(flat)
    if clean is not flat:
        notes.append(tr("puntini tolti"))
    if confidence is not None:
        crop = _crop(clean)
        upright = confidence(crop)
        if upright < 80:
            turned = confidence(np.ascontiguousarray(crop[::-1, ::-1]))
            if turned > upright + 10:
                h, w = clean.shape
                clean = np.ascontiguousarray(clean[::-1, ::-1])
                matrix = matrix * pymupdf.Matrix(-1, 0, 0, -1, w, h)
                degrees += 180
                notes.append("capovolta")
    return Prepared(image(clean), matrix, degrees, tuple(notes))


def prepare(page: pymupdf.Page, confidence=None, dpi: int = DPI) -> Prepared:
    return finish(capture(page, dpi), confidence)
