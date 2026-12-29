"""Riduzione del peso: ogni immagine è trattata per quello che è, testo e disegni non si toccano mai.

- Foto a colori: ricampionate con Lanczos in luce lineare, poi JPEG con jpegli e un passaggio senza perdita di MozJPEG.
- Foto in grigio: stessa riduzione, JPEG e passaggio MozJPEG.
- Disegni e schermate (pochi colori): restano senza perdita, al massimo ridotti di risoluzione.
- Bianco e nero: CCITT G4, senza perdita. Mai JBIG2 con simboli, che può scambiare le cifre.
- Un JPEG già leggero quanto richiesto non viene ricompresso: solo riordinato senza perdita.
- Nessuna immagine viene ingrandita, e una versione nuova si tiene solo se pesa meno di quella vecchia.
"""
from __future__ import annotations

import dataclasses
import logging
import zlib
from dataclasses import dataclass

import pymupdf

from . import i18n
from .i18n import tr

log = logging.getLogger(__name__)
SMALL = 48                      # sotto questo lato in pixel non vale la pena
_STD_LUMA = (16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17,
             22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78,
             87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99)
_ZIGZAG = (0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7,
           14, 21, 28, 35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39,
           46, 53, 60, 61, 54, 47, 55, 62, 63)


@dataclass
class Recipe:
    """Come comprimere. Le risoluzioni sono in punti per pollice; 0 vuol dire «non ridurre»."""
    color_dpi: int = 150
    gray_dpi: int = 150
    mono_dpi: int = 300
    quality: int = 75
    gray: bool = False              # tutto in scala di grigi
    fonts: bool = True              # tieni solo le lettere usate
    metadata: bool = False          # togli autore, titolo e simili
    thumbs: bool = True             # togli le miniature incorporate
    unused: bool = True             # togli oggetti non usati e doppioni
    tidy: bool = True               # riordina la struttura
    deep: bool = False              # compressione massima di testo e caratteri: molto più lenta
    target: int = 0                 # peso massimo in byte; 0 = nessun limite

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Recipe:
        base = cls()
        known = {f.name: type(getattr(base, f.name)) for f in dataclasses.fields(cls)}
        clean = {}
        for name, kind in known.items():
            if name in data:
                try:
                    clean[name] = kind(data[name])
                except (TypeError, ValueError):
                    continue
        out = cls(**clean)
        out.quality = min(100, max(10, out.quality))
        for name in ("color_dpi", "gray_dpi", "mono_dpi"):
            setattr(out, name, 0 if getattr(out, name) <= 0 else min(1200, max(36, getattr(out, name))))
        out.target = max(0, out.target)
        return out

    def words(self) -> str:
        """Le scelte in una riga, per chi legge o ascolta l'elenco."""
        if self.color_dpi == self.gray_dpi:
            dpi = f"{self.color_dpi} ppi" if self.color_dpi else tr("risoluzione intatta")
        else:
            dpi = tr("colore {0}, grigio {1} ppi").format(self.color_dpi or 'intatto', self.gray_dpi or 'intatto')
        parts = [dpi, tr("qualità {0}").format(self.quality)]
        if self.gray:
            parts.append(tr("in grigio"))
        if self.deep:
            parts.append(tr("compressione massima"))
        if self.target:
            parts.append(tr("entro {0}").format(human(self.target)))
        return ", ".join(parts)


# I preset di serie: nome e ricetta. L'ordine è quello in cui si mostrano.
BUILT_IN: tuple[tuple[str, Recipe], ...] = (
    (tr("Schermo"), Recipe(color_dpi=96, gray_dpi=96, mono_dpi=200, quality=60)),
    (tr("E-mail"), Recipe(color_dpi=130, gray_dpi=130, mono_dpi=300, quality=70)),
    (tr("Stampa"), Recipe(color_dpi=220, gray_dpi=220, mono_dpi=600, quality=84)),
    (tr("Massima qualità"), Recipe(color_dpi=0, gray_dpi=0, mono_dpi=0, quality=92)),
    (tr("Solo pulizia, senza perdita"), Recipe(color_dpi=0, gray_dpi=0, mono_dpi=0, quality=100)),
)
DEFAULT = BUILT_IN[1][0]
_SOURCE = ("Schermo", "E-mail", "Stampa", "Massima qualità", "Solo pulizia, senza perdita")


def local(name: str) -> str:
    """Il nome di un preset di serie nella lingua in uso, anche se è stato salvato in un'altra."""
    return dict(zip(_SOURCE, (n for n, _ in BUILT_IN), strict=True)).get(i18n.source(name, _SOURCE), name)


def human(size: float) -> str:
    """Un peso in parole: 850 KB, 2,4 MB."""
    if size < 1000:
        return f"{int(size)} byte"
    if size < 999_500:
        return f"{size / 1000:.0f} KB"
    text = f"{size / 1_000_000:.1f}" if size < 99_950_000 else f"{size / 1_000_000:.0f}"
    return f"{i18n.decimal(text)} MB"


# ---------------------------------------------------------------- JPEG
def jpeg_quality(data: bytes) -> int:
    """La qualità con cui è stato salvato un JPEG, stimata dalla sua tabella di quantizzazione. 0 se non si capisce."""
    pos = 2
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        marker, size = data[pos + 1], int.from_bytes(data[pos + 2:pos + 4], "big")
        if marker == 0xDB:
            body, at = data[pos + 4:pos + 2 + size], 0
            while at < len(body):
                wide, ident = body[at] >> 4, body[at] & 15
                step = 128 if wide else 64
                table = body[at + 1:at + 1 + step]
                if len(table) < step:
                    return 0
                if ident == 0:
                    values = [int.from_bytes(table[2 * k:2 * k + 2], "big") if wide else table[k] for k in range(64)]
                    ratio = sum(100 * values[k] / _STD_LUMA[_ZIGZAG[k]] for k in range(64)) / 64
                    quality = (200 - ratio) / 2 if ratio <= 100 else 5000 / max(ratio, 1)
                    return int(min(100, max(1, round(quality))))
                at += 1 + step
        if marker == 0xDA:
            break
        pos += 2 + size
    return 0


def _polish(data: bytes) -> bytes:
    """Passaggio senza perdita di MozJPEG: stessi pixel, meno byte. Se non c'è, il JPEG resta com'è."""
    try:
        import mozjpeg_lossless_optimization as moz
        out = moz.optimize(data)
        return out if len(out) < len(data) else data
    except Exception as exc:            # libreria assente o JPEG insolito: non è un errore per chi comprime
        log.debug("mozjpeg non usato: %s", type(exc).__name__)
        return data


def _jpeg(samples: bytes, width: int, height: int, channels: int, quality: int) -> bytes:
    """JPEG di qualità: jpegli per il colore, libjpeg per grigio e quadricromia, poi MozJPEG senza perdita."""
    data = b""
    if channels == 3:
        try:
            import pyjpegli
            data = pyjpegli.encode(samples, width, height, quality)
        except Exception as exc:
            log.debug("jpegli non usato: %s", type(exc).__name__)
    if not data:
        space = {3: pymupdf.csRGB, 4: pymupdf.csCMYK}.get(channels, pymupdf.csGRAY)
        data = pymupdf.Pixmap(space, width, height, samples, False).tobytes("jpeg", jpg_quality=quality)
    return _polish(data)


# ---------------------------------------------------------------- ricampionamento
def _axis(arr, size: int):
    """Riduce il primo asse a `size` con Lanczos a tre lobi, a blocchi per non riempire la memoria."""
    import numpy as np
    n = arr.shape[0]
    scale = n / size
    flat = arr.reshape(n, -1)
    out = np.empty((size, flat.shape[1]), dtype=np.float32)
    reach = int(np.ceil(3 * scale)) + 1
    for start in range(0, size, 256):
        stop = min(size, start + 256)
        centers = (np.arange(start, stop) + .5) * scale
        lo, hi = max(0, int(centers[0]) - reach), min(n, int(centers[-1]) + reach + 1)
        x = (np.arange(lo, hi)[None, :] + .5 - centers[:, None]) / scale
        w = np.where(np.abs(x) < 3, np.sinc(x) * np.sinc(x / 3), 0).astype(np.float32)
        w /= w.sum(axis=1, keepdims=True)
        out[start:stop] = w @ flat[lo:hi]
    return out.reshape(size, *arr.shape[1:])


def shrink(samples: bytes, width: int, height: int, channels: int, new_w: int, new_h: int) -> bytes:
    """Riduce un'immagine a 8 bit in luce lineare: i mezzi toni restano quelli veri, senza scurire i dettagli fini."""
    import numpy as np
    arr = np.frombuffer(samples, dtype=np.uint8).reshape(height, width, channels)
    if channels == 4:       # quadricromia: sono quantità d'inchiostro, non luce, e si mediano così come sono
        ink = _axis(arr.astype(np.float32), new_h)
        ink = _axis(ink.swapaxes(0, 1), new_w).swapaxes(0, 1)
        return np.clip(ink + .5, 0, 255).astype(np.uint8).tobytes()
    level = np.arange(256, dtype=np.float32) / 255
    to_linear = np.where(level <= .04045, level / 12.92, ((level + .055) / 1.055) ** 2.4).astype(np.float32)
    lin = to_linear[arr]
    lin = _axis(lin, new_h)
    lin = _axis(lin.swapaxes(0, 1), new_w).swapaxes(0, 1)
    lin = np.clip(lin, 0, 1)
    back = np.where(lin <= .0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - .055)
    return np.clip(back * 255 + .5, 0, 255).astype(np.uint8).tobytes()


def _is_drawing(samples: bytes, width: int, height: int, channels: int) -> bool:
    """Pochi colori netti: un disegno, un logo o una schermata, che il JPEG sporcherebbe."""
    import numpy as np
    arr = np.frombuffer(samples, dtype=np.uint8).reshape(height, width, channels)
    step = max(1, int((width * height / 60_000) ** .5))
    part = arr[::step, ::step].reshape(-1, channels).astype(np.uint32)
    codes = part[:, 0] if channels == 1 else (part[:, 0] << 16) | (part[:, 1] << 8) | part[:, 2]
    if channels == 4:
        codes = (codes << 8) | part[:, 3]
    return len(np.unique(codes)) <= (48 if channels == 1 else 256)


# ---------------------------------------------------------------- immagini del documento
def _shown(doc: pymupdf.Document, progress=None) -> dict[int, float]:
    """Per ogni immagine, la risoluzione più alta con cui compare in una pagina."""
    best: dict[int, float] = {}
    for n, page in enumerate(doc):
        try:
            infos = page.get_image_info(xrefs=True)
        except Exception as exc:
            log.debug("pagina %d senza elenco immagini: %s", n, type(exc).__name__)
            continue
        for info in infos:
            xref, box = info.get("xref", 0), pymupdf.Rect(info["bbox"])
            if xref and box.width > 1 and box.height > 1:
                dpi = max(info["width"] / box.width, info["height"] / box.height) * 72
                best[xref] = max(best.get(xref, 0), dpi)
        if progress:
            progress(n + 1, len(doc))
    return best


def _key(doc: pymupdf.Document, xref: int, name: str) -> str:
    kind, value = doc.xref_get_key(xref, name)
    return "" if kind == "null" else value


def _plain(doc: pymupdf.Document, xref: int) -> tuple[str, int] | None:
    """(filtro, componenti) se l'immagine si può riscrivere senza cambiarne il senso; altrimenti None."""
    if _key(doc, xref, "Subtype") != "/Image" or _key(doc, xref, "ImageMask") == "true":
        return None
    if _key(doc, xref, "Decode") or _key(doc, xref, "Mask") or _key(doc, xref, "OPI") or _key(doc, xref, "Alternates"):
        return None
    bits = _key(doc, xref, "BitsPerComponent")
    space = _key(doc, xref, "ColorSpace")
    if space.endswith(" R") and space[:-4].strip().isdigit():
        inner = doc.xref_object(int(space.split()[0]), compressed=True)
        space = inner if inner.startswith("[") else space
    channels = 0
    if space == "/DeviceRGB" or space.startswith("[/CalRGB"):
        channels = 3
    elif space == "/DeviceGray" or space.startswith("[/CalGray"):
        channels = 1
    elif space.startswith("[/ICCBased"):
        ref = space.split()[1]
        count = doc.xref_get_key(int(ref), "N")[1] if ref.isdigit() else ""
        channels = {"1": 1, "3": 3, "4": 4}.get(count, 0)
    elif space == "/DeviceCMYK":
        channels = 4
    if not channels or bits not in ("8", "16"):
        return None
    flt = _key(doc, xref, "Filter").strip("[] ")
    if flt not in ("/DCTDecode", "/FlateDecode", "/LZWDecode", "/RunLengthDecode", ""):
        return None                     # JPEG 2000 e simili restano come sono
    return flt, channels


def _replace(doc: pymupdf.Document, xref: int, data: bytes, flt: str, width: int, height: int) -> None:
    doc.update_stream(xref, data, new=False, compress=False)
    doc.xref_set_key(xref, "Filter", flt)
    doc.xref_set_key(xref, "DecodeParms", "null")
    doc.xref_set_key(xref, "Width", str(width))
    doc.xref_set_key(xref, "Height", str(height))
    doc.xref_set_key(xref, "BitsPerComponent", "8")


def _deflate(data: bytes, deep: bool) -> bytes:
    if deep:
        try:
            import zopfli.zlib
            return zopfli.zlib.compress(data, numiterations=10)
        except Exception as exc:
            log.debug("zopfli non usato: %s", type(exc).__name__)
    return zlib.compress(data, 9)


def _image(doc: pymupdf.Document, xref: int, dpi: float, recipe: Recipe) -> int:
    """Riscrive un'immagine se conviene. Restituisce i byte risparmiati."""
    plain = _plain(doc, xref)
    if not plain:
        return 0
    flt, channels = plain
    old = doc.xref_stream_raw(xref)
    width, height = int(_key(doc, xref, "Width") or 0), int(_key(doc, xref, "Height") or 0)
    if min(width, height) < SMALL or len(old) < 2048:
        return 0
    lossless = recipe.quality >= 100
    wanted = recipe.gray_dpi if channels == 1 else recipe.color_dpi
    factor = wanted / dpi if wanted and dpi > wanted * 1.2 else 1.0
    new_w, new_h = max(1, round(width * factor)), max(1, round(height * factor))
    was_jpeg = flt == "/DCTDecode"
    if factor == 1.0:
        if was_jpeg:
            if lossless or jpeg_quality(old) <= recipe.quality + 3:
                better = _polish(old)           # già leggero quanto chiesto: solo riordinato, pixel identici
                if len(better) < len(old):
                    doc.update_stream(xref, better, new=False, compress=False)
                    doc.xref_set_key(xref, "Filter", "/DCTDecode")      # update_stream toglie il filtro
                return len(old) - len(better) if len(better) < len(old) else 0
        elif lossless and not recipe.deep:
            return 0
    pix = pymupdf.Pixmap(doc, xref)
    if pix.alpha or pix.n != channels or (pix.width, pix.height) != (width, height):
        return 0
    samples = pix.samples
    drawing = not was_jpeg and _is_drawing(samples, width, height, channels)
    if factor < 1.0:
        samples = shrink(samples, width, height, channels, new_w, new_h)
    if (drawing or lossless) and not (was_jpeg and factor < 1.0):
        if was_jpeg:
            return 0
        new, new_flt = _deflate(samples, recipe.deep), "/FlateDecode"
    else:
        quality = recipe.quality if not was_jpeg else min(recipe.quality, jpeg_quality(old) or recipe.quality)
        new, new_flt = _jpeg(samples, new_w, new_h, channels, min(quality, 97)), "/DCTDecode"
    if len(new) >= len(old) * .97:      # una versione nuova si tiene solo se pesa davvero meno
        return 0
    _replace(doc, xref, new, new_flt, new_w, new_h)
    return len(old) - len(new)


def _bitonal(doc: pymupdf.Document, recipe: Recipe) -> None:
    """Bianco e nero: CCITT G4 senza perdita e, se chiesto, meno risoluzione. Lo fa MuPDF, solo se pesa meno."""
    mupdf = pymupdf.mupdf
    opts = mupdf.PdfImageRewriterOptions()
    opts.bitonal_image_recompress_method = mupdf.FZ_RECOMPRESS_FAX
    if recipe.mono_dpi:
        opts.bitonal_image_subsample_method = mupdf.FZ_SUBSAMPLE_AVERAGE
        opts.bitonal_image_subsample_threshold = int(recipe.mono_dpi * 1.2)
        opts.bitonal_image_subsample_to = recipe.mono_dpi
    if hasattr(opts, "recompress_when"):
        opts.recompress_when = mupdf.FZ_RECOMPRESS_WHEN_SMALLER
    try:
        doc.rewrite_images(options=opts)
    except Exception as exc:
        log.debug("bianco e nero lasciato com'è: %s", type(exc).__name__)


def _streams(doc: pymupdf.Document, progress=None) -> None:
    """Compressione massima di testo, caratteri e disegni: stesso contenuto, più tempo."""
    try:
        import zopfli.zlib
    except Exception:
        return
    todo = [x for x in range(1, doc.xref_length()) if doc.xref_is_stream(x)
            and _key(doc, x, "Filter") in ("/FlateDecode", "") and not _key(doc, x, "DecodeParms")
            and _key(doc, x, "Subtype") != "/Image" and _key(doc, x, "Type") not in ("/XRef", "/ObjStm")]
    for n, xref in enumerate(todo):
        try:
            old, raw = doc.xref_stream_raw(xref), doc.xref_stream(xref)
            if raw and len(raw) < 8_000_000:
                new = zopfli.zlib.compress(raw, numiterations=10)
                if len(new) < len(old):
                    doc.update_stream(xref, new, new=False, compress=False)
                    doc.xref_set_key(xref, "Filter", "/FlateDecode")
        except Exception as exc:
            log.debug("flusso %d lasciato com'è: %s", xref, type(exc).__name__)
        if progress:
            progress(n + 1, len(todo))


def _once(data: bytes, password: str, recipe: Recipe, progress=None) -> tuple[bytes, dict]:
    doc = pymupdf.open("pdf", data)
    try:
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError(tr("password errata"))
        steps = 3 if recipe.deep else 2

        def part(k: int):
            return (lambda done, total: progress(int(100 * (k + done / max(total, 1)) / steps), 100)) if progress \
                else None
        if recipe.gray:
            for page in doc:
                page.recolor(1)
        shown = _shown(doc)
        saved, changed = 0, 0
        for n, (xref, dpi) in enumerate(sorted(shown.items())):
            try:
                gain = _image(doc, xref, dpi, recipe)
            except Exception as exc:            # un'immagine strana resta com'è: il documento non si rovina
                log.debug("immagine %d lasciata com'è: %s", xref, type(exc).__name__)
                gain = 0
            saved, changed = saved + gain, changed + bool(gain)
            if progress:
                part(0)(n + 1, len(shown))
        _bitonal(doc, recipe)
        if recipe.fonts:
            try:
                doc.subset_fonts()
            except Exception as exc:
                log.debug("caratteri lasciati interi: %s", type(exc).__name__)
        if recipe.metadata:
            doc.set_metadata({})
            doc.del_xml_metadata()
        if recipe.thumbs:
            for page in doc:
                if _key(doc, page.xref, "Thumb"):
                    doc.xref_set_key(page.xref, "Thumb", "null")
        if recipe.deep:
            _streams(doc, part(1))
        out = doc.tobytes(garbage=4 if recipe.unused else 0, deflate=1, deflate_images=1, deflate_fonts=1,
                          use_objstms=1 if recipe.tidy else 0, clean=bool(recipe.tidy),
                          encryption=pymupdf.PDF_ENCRYPT_KEEP)
        if progress:
            progress(100, 100)
        return out, {"images": len(shown), "changed": changed, "image_bytes": saved}
    finally:
        doc.close()


def squeeze(data: bytes, recipe: Recipe, password: str = "", progress=None) -> tuple[bytes, dict]:
    """Comprime un PDF. Restituisce i byte nuovi e un resoconto; non restituisce mai un file più pesante.

    Con `recipe.target` scende per gradi di risoluzione e qualità finché il peso rientra, e dice se non ce la fa.
    """
    out, info = _once(data, password, recipe, progress)
    used = recipe
    if recipe.target and len(out) > recipe.target:
        for scale, quality in ((.85, -8), (.7, -15), (.55, -22), (.45, -30), (.35, -38), (.25, -45)):
            trial = dataclasses.replace(
                recipe, quality=max(25, min(recipe.quality, 90) + quality),
                color_dpi=max(50, int((recipe.color_dpi or 200) * scale)),
                gray_dpi=max(50, int((recipe.gray_dpi or 200) * scale)),
                mono_dpi=max(150, int((recipe.mono_dpi or 400) * max(scale, .5))))
            attempt, attempt_info = _once(data, password, trial)
            if len(attempt) < len(out):
                out, info, used = attempt, attempt_info, trial
            if len(out) <= recipe.target:
                break
    info |= {"before": len(data), "after": len(out), "used": used.to_dict(),
             "reached": not recipe.target or len(out) <= recipe.target,
             "smaller": len(out) < len(data) * .99}             # meno dell'1% non è un risparmio
    if not info["smaller"]:
        out, info["after"] = data, len(data)
    return out, info


# ---------------------------------------------------------------- consiglio
def advise(data: bytes, password: str = "") -> dict:
    """Guarda com'è fatto un PDF e dice quale preset gli sta meglio, in parole."""
    doc = pymupdf.open("pdf", data)
    try:
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError(tr("password errata"))
        shown = _shown(doc)
        image_bytes = sum(len(doc.xref_stream_raw(x)) for x in shown)
        share = image_bytes / max(len(data), 1)
        full = 0
        for page in doc:
            area = abs(page.rect)
            if any(abs(pymupdf.Rect(i["bbox"]) & page.rect) > .8 * area for i in page.get_image_info()):
                full += 1
        scans = full >= max(1, .8 * len(doc))
        heavy = [d for x, d in shown.items() if len(doc.xref_stream_raw(x)) > 20_000]
        dpi = sorted(heavy)[len(heavy) // 2] if heavy else 0
        signed = any(w.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE and w.field_value
                     for page in doc for w in page.widgets())
        if share < .15:
            kind, preset, why = "text", tr("Solo pulizia, senza perdita"), tr(
                    "Quasi tutto testo: c'è poco da togliere.")
        elif scans:
            kind, preset = "scan", DEFAULT
            why = tr("Scansione a circa {0:.0f} ppi: «E-mail» la alleggerisce restando leggibile.").format(dpi)
        else:
            kind, preset = "photos", DEFAULT if dpi > 160 else tr("Massima qualità")
            why = (tr("Foto a circa {0:.0f} ppi: «E-mail» le riduce senza differenze "
                      "evidenti a schermo.").format(dpi) if dpi > 160
                   else tr("Le immagini sono già a bassa risoluzione: meglio non ridurle ancora."))
        return {"kind": kind, "preset": preset, "why": why, "dpi": round(dpi), "share": round(share, 3),
                "pages": len(doc), "signed": signed}
    finally:
        doc.close()
