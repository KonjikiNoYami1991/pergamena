"""OCR con Tesseract: aggiunge un livello di testo invisibile alle scansioni.

Prima di leggere, la pagina viene raddrizzata, girata dal verso giusto e liberata da ombre e puntini
(scanprep): su pagine storte, capovolte o fotografate è la differenza tra leggere quasi tutto e quasi niente.

Tesseract è dentro Pergamena (pacchetto tesserocr) con italiano e inglese già pronti. Le altre
lingue si scaricano dal progetto Tesseract. Dove tesserocr non c'è, come su macOS prima del 15,
si usa quello installato nel sistema.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import ssl
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import pymupdf
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from . import paths, scanprep
from .engine import PdfDoc, PdfError, atomic_write
from .i18n import tr

os.environ.setdefault("OMP_THREAD_LIMIT", "1")      # una pagina per filo di esecuzione rende di più
try:
    import tesserocr
except ImportError:
    tesserocr = None

log = logging.getLogger(__name__)
DPI = 300
BUNDLED = paths.ASSETS / "tessdata"
SOURCE = "https://github.com/tesseract-ocr/tessdata_fast/raw/4.1.0/{}.traineddata"
NAMES = {"ita": tr("Italiano"), "eng": tr("Inglese")}
CATALOG = {
    # codice: (nome, byte, SHA-256 del file nella versione 4.1.0 di tessdata_fast)
    "afr": (tr("Afrikaans"), 2652786, "126d480bfae95be2a911ed4916465e27bde75fea2da631e21b96762e5f239646"),
    "sqi": (tr("Albanese"), 1874705, "1d89621d9afe8ddf35b403ecf8951edea52c3a960d241f287b1a7b2c5ba8daac"),
    "ara": (tr("Arabo"), 1432056, "e3206d3dc87fd50c24a0fb9f01838615911d25168f4e64415244b67d2bb3e729"),
    "hye": (tr("Armeno"), 3463717, "b701d0d95799a716143dedb0197504e56f27a1bb133d6607ff5778c6988cb67c"),
    "eus": (tr("Basco"), 5175921, "40e7418296c355d9fd9ca843d115c51e740089e576e887443e61704823cd6624"),
    "bel": (tr("Bielorusso"), 3692098, "9c6668a0b202f3dcfe074b64620d108e1902ca7498a40b5a11b4a3da6112d58f"),
    "bos": (tr("Bosniaco"), 2498242, "6cc8cc87cf1afbfa6a41febb725dbadb14bed96a46685906440a6eb8a7892f04"),
    "bul": (tr("Bulgaro"), 1675212, "aebc9b0fcc8cfaf8a9f38a02bb7b85052bd850744696a2c11cf0081820e5b21e"),
    "cat": (tr("Catalano"), 1146012, "250db73cd5b380d2798581295dc12f20d0828cdb335a65d833d12dfdbf57117d"),
    "ces": (tr("Ceco"), 3795684, "934bcaf97ef3348413263331131c9fa7f55f30db333c711929c124fb635f7e1b"),
    "chi_sim": (tr("Cinese semplificato"), 2469156, "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730"),
    "chi_tra": (tr("Cinese tradizionale"), 2366642, "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b"),
    "kor": (tr("Coreano"), 1677415, "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2"),
    "cos": (tr("Corso"), 2299099, "018952d1b4b3d4fd6ee5ebbacf90603c9cef6221951359937c274fe1f190f8d3"),
    "hrv": (tr("Croato"), 4103348, "9e515d9832ce259dbab550b1cc6b998f8b929faf2edacaaca981b05adb130571"),
    "dan": (tr("Danese"), 2580059, "acb1fd074487a31d1294fcdfd7d7c673467ffd8aeacb2ccd61ebcbf04eb4e2fa"),
    "heb": (tr("Ebraico"), 961404, "11f9e43ab227f786352a50f75c94c2e9906f1baba86d93276da19da7ce0904db"),
    "est": (tr("Estone"), 4458101, "515d4a773682b286369511e83fe412bcff16a92a886f99c761c1d760a7e30456"),
    "fin": (tr("Finlandese"), 7865732, "61a04cd62b507c3d9ae0e1cda399e6715ebf49dea9df47897c8acdcd3bd3e13c"),
    "fra": (tr("Francese"), 1130365, "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"),
    "glg": (tr("Gallego"), 2554555, "7947619c5544d86849f563bd737ad90dbea9f5319fbd838c4747a7a1cd40b260"),
    "cym": (tr("Gallese"), 2208919, "7f6ee3374749645a7c92dfe773f5c3d6492194d371712ecfd775edc53c363fb4"),
    "kat": (tr("Georgiano"), 2524769, "557abb6f1c68bc1b286f1bdd00bb6b82f85a427a91899807dab6c2f6c7986731"),
    "jpn": (tr("Giapponese"), 2471260, "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d"),
    "ell": (tr("Greco"), 1419514, "4fba8a0b461038d51f1c20d043d4f2ac38c4e778f1b90830847f7bd8fa3ba726"),
    "grc": (tr("Greco antico"), 2246328, "57b735557eeb67503803cf9f99786dd0b62417931352601952a0b1a23b6c4759"),
    "hin": (tr("Hindi"), 1122751, "4c73ffc59d497c186b19d1e90f5d721d678ea6b2e277b719bee4e2af12271825"),
    "ind": (tr("Indonesiano"), 1122661, "69786901da87ab8766c1ea7fbb10b28f2110c14da3f6c8f2735df131fba95d88"),
    "gle": (tr("Irlandese"), 1181824, "2fe9ba6119aac7e2a20d6cfb69ed91afe9520f41bc7e3a903f84280f2663858d"),
    "isl": (tr("Islandese"), 2278973, "5ec828c363f3f0062c3caf08216677cf5f3c0c981b05fab445123a16b98f10a9"),
    "ita_old": (tr("Italiano antico"), 3286123, "ee85de25acf70d5eeefdb3012424814a18ab368183099cc2c3f2fe2d3dce3b02"),
    "lat": (tr("Latino"), 3187463, "3859d8ba60404f4b79830622625bbc76fb4ee2808eac1ad360ffa77f0a533328"),
    "lav": (tr("Lettone"), 2717247, "7d9eaf22254b381f18b806cd6cb647862a397a7221adbce3e22cc421793a8847"),
    "lit": (tr("Lituano"), 3154896, "1e383df5b055583bc01cb5764ecdf74c540753f2cb3f8205e7105361da4bc989"),
    "ltz": (tr("Lussemburghese"), 2606426, "5516a78efa30c050da7eb0727fec3de59670c19735c00678a67fdad98e4b3ec1"),
    "mkd": (tr("Macedone"), 1600188, "58622bf154830fa62103359938564aeb8112b929759e22a48224f3ecfaac34c6"),
    "msa": (tr("Malese"), 1747801, "e41a3e5febfec50c90371eb1cbb17a48b10cad387900e3420b1f134c1b766cba"),
    "mlt": (tr("Maltese"), 2308796, "3040b443d5d49e4183da0eaaf58d1033c3a616153d35d2342a56777f9bbb31c7"),
    "nor": (tr("Norvegese"), 3610079, "0451eb4f8049ae78196806bf878a389a2f40f1386fe038568cf4441226ba6ef2"),
    "oci": (tr("Occitano"), 6322087, "747b9be4c5b80b4c730ce4f426a3b85060a1bb0de54cd566fcbdcb7f407940c9"),
    "nld": (tr("Olandese"), 6050296, "ced0e5e046a84c908a6aa7accbef9a232c4a5d9a8276691b81c6ee64d02963f6"),
    "fas": (tr("Persiano"), 431500, "db1c0a91208aff00d3cf1ed2c1d23f76419afd5f024688b4f71adc3f2ce4a505"),
    "pol": (tr("Polacco"), 4765518, "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2"),
    "por": (tr("Portoghese"), 1982756, "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb"),
    "ron": (tr("Rumeno"), 2376323, "9adfde6b51ba4b97efd10ea37c3070fd3fc2bad7815e81f5c3c198cd96216cc9"),
    "rus": (tr("Russo"), 3861738, "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225"),
    "srp": (tr("Serbo"), 2149931, "aa41ae3d9cc705e60d398ab38a5c3cc8b772c0d420c7d4f0859beb13d0e321b6"),
    "srp_latn": (tr("Serbo latino"), 3281787, "54b2e001bd8a336bdffc249c1487b8b7cb712f0a031f2551930ba050ebefa2a0"),
    "slk": (tr("Slovacco"), 4427661, "fbcc400a9c74c6a13d922fcb1211b655d1b165387b675ed75cd2dbd756b974a5"),
    "slv": (tr("Sloveno"), 3003829, "b937632c17ce5fdf20535d25feec044da10a0c4c8234f4302d5606fd671cf60d"),
    "spa": (tr("Spagnolo"), 2294433, "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464"),
    "swe": (tr("Svedese"), 4167034, "f7304988d41f833efebcc2d529df54b1903ecebbc3da1faabd19a0fddd4fe586"),
    "deu": (tr("Tedesco"), 1525436, "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d"),
    "tha": (tr("Thai"), 1072600, "294227cc2d1292b0acb28d61d4115c88252b96d466ca90b417cf4cf0c67bf07c"),
    "tur": (tr("Turco"), 4550554, "7393381111e1152420fc4092cb44eef4237580d21b92bf30d7d221aad192c6b7"),
    "ukr": (tr("Ucraino"), 3825102, "d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b"),
    "hun": (tr("Ungherese"), 5296273, "35067e7cfe102dcdc953f9a758fdfaa6296b17a1ee6d874ee780fa306430b9fb"),
    "vie": (tr("Vietnamita"), 531275, "79df64caf7bcfb2a27df5042ecb6121e196eada34da774956995747636d5bfa1"),
    "yid": (tr("Yiddish"), 545606, "f9a3d74076460a505dc0c6b59a0f5bd1108c6436d570954223b3695988d1666d"),
}


def name(code: str) -> str:
    return NAMES.get(code) or CATALOG.get(code, (code,))[0]


def _local() -> Path:
    return paths.data_dir() / "tessdata"


def available() -> bool:
    return tesserocr is not None or paths.find("tesseract") is not None


def _found(folder: Path) -> list[str]:
    return sorted(p.name.removesuffix(".traineddata") for p in folder.glob("*.traineddata"))


def languages() -> list[str]:
    if tesserocr is not None:
        return sorted({*_found(BUNDLED), *_found(_local())})
    if not available():
        return []
    try:
        res = paths.run([paths.find("tesseract"), "--list-langs"], timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    names = (res.stdout or res.stderr).decode(errors="replace").splitlines()[1:]
    return [n.strip() for n in names if n.strip() and n.strip() != "osd"]


def _tessdata(langs: str) -> str:
    """Tesseract legge le lingue da una sola cartella: se ne serve una scaricata si usa quella dell'utente."""
    wanted = langs.split("+")
    if all((BUNDLED / f"{c}.traineddata").exists() for c in wanted):
        return str(BUNDLED)
    folder = _local()
    for item in BUNDLED.iterdir():
        target = folder / item.name
        if not target.exists():
            atomic_write(target, item.read_bytes())
    return str(folder)


def download(code: str, progress=None, cancelled=lambda: False) -> None:
    """Scarica una lingua dal progetto Tesseract e la tiene solo se l'impronta è quella attesa."""
    import certifi
    title, size, digest = CATALOG[code]
    context = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or certifi.where())
    data = bytearray()
    try:
        with urllib.request.urlopen(SOURCE.format(code), timeout=30, context=context) as answer:
            while chunk := answer.read(65536):
                data += chunk
                if cancelled():
                    return
                if len(data) > size:
                    break
                if progress:
                    progress(len(data), size)
    except OSError as exc:
        log.warning("lingua %s non scaricata: %s", code, exc)
        raise PdfError(tr("Non riesco a scaricare «{0}». Controlla la connessione e riprova.").format(title)) from exc
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise PdfError(tr("Il file di «{0}» non è arrivato integro: non lo installo. Riprova più tardi.").format(title))
    folder = _local()
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / f"{code}.traineddata", bytes(data))


def remove(code: str) -> None:
    (_local() / f"{code}.traineddata").unlink(missing_ok=True)


def install_hint() -> str:
    return tr("Il riconoscimento del testo usa Tesseract, che su questo sistema va installato a parte.\n\n") + \
        paths.install_hint("tesseract")


def _confidence(langs: str):
    """Quanto Tesseract si fida di ciò che legge in un ritaglio: serve a scanprep per capire il verso."""
    if tesserocr is None:
        return None

    def measure(gray) -> float:
        with tesserocr.PyTessBaseAPI(path=_tessdata(langs), lang=langs) as api:
            api.SetVariable("user_defined_dpi", str(DPI))
            api.SetImageBytes(gray.tobytes(), gray.shape[1], gray.shape[0], 1, gray.shape[1])
            api.Recognize()
            return float(api.MeanTextConf())
    return measure


def read(shot: scanprep.Capture, langs: str) -> tuple[bytes, pymupdf.Matrix]:
    """Il testo invisibile di una pagina già disegnata, e la matrice che lo riporta sopra la pagina."""
    ready = scanprep.finish(shot, _confidence(langs))
    if ready.notes:
        log.info("pagina preparata: %s", ", ".join(ready.notes))
    return read_page(ready.image, langs), ready.matrix


def place(page: pymupdf.Page, data: bytes, matrix: pymupdf.Matrix) -> None:
    """Mette il testo invisibile sopra la pagina, anche se per leggerla è stata girata di un angolo qualsiasi.

    `show_pdf_page` sa girare solo di quarti di giro: gli si fa inserire il livello, poi si riscrive la
    trasformazione con quella esatta."""
    layer = pymupdf.open("pdf", data)
    try:
        if not layer[0].get_text().strip():
            return
        height = layer[0].rect.height
        rotation = page.rotation
        # dallo spazio del livello (y verso l'alto) ai punti dell'immagine, alla pagina, al PDF senza rotazione
        whole = pymupdf.Matrix(1, 0, 0, -1, 0, height) * pymupdf.Matrix(DPI / 72, DPI / 72) * ~matrix
        whole *= page.derotation_matrix
        page.set_rotation(0)
        whole *= ~page.transformation_matrix
        before = set(page.get_contents())
        page.show_pdf_page(page.rect, layer, 0)
        page.set_rotation(rotation)
        doc = page.parent
        for xref in page.get_contents():
            if xref in before:
                continue
            found = re.search(rb"/(\S+)\s+Do", doc.xref_stream(xref))
            if not found:
                continue
            name = found[1].decode()
            kind, form = doc.xref_get_key(page.xref, f"Resources/XObject/{name}")
            if kind != "xref":
                continue
            # show_pdf_page adatta il livello al rettangolo dentro il suo involucro: lì non serve più
            doc.xref_set_key(int(form.split()[0]), "Matrix", "[1 0 0 1 0 0]")
            numbers = " ".join(f"{v:.6f}" for v in whole)
            doc.update_stream(xref, f"q {numbers} cm /{name} Do Q".encode())
    finally:
        layer.close()


def read_page(png: bytes, langs: str) -> bytes:
    """Un PDF di una pagina con il solo testo invisibile. Accetta PNG oppure PGM."""
    if tesserocr is None:
        cmd = [paths.find("tesseract"), "stdin", "stdout", "-l", langs, "--dpi", str(DPI),
               "-c", "textonly_pdf=1", "pdf"]
        res = paths.run(cmd, data=png, timeout=300, env={"OMP_THREAD_LIMIT": "1"})
        if res.returncode:
            raise PdfError(res.stderr.decode(errors="replace")[-300:])
        return res.stdout
    with tempfile.TemporaryDirectory(prefix="pergamena-ocr-", ignore_cleanup_errors=True) as tmp:
        source, out = os.path.join(tmp, "in.pgm" if png[:2] == b"P5" else "in.png"), os.path.join(tmp, "out")
        Path(source).write_bytes(png)
        with tesserocr.PyTessBaseAPI(path=_tessdata(langs), lang=langs) as api:
            for key, value in (("tessedit_create_pdf", "1"), ("textonly_pdf", "1"), ("user_defined_dpi", str(DPI))):
                api.SetVariable(key, value)
            if not api.ProcessPages(out, source):
                raise PdfError(tr("Tesseract non è riuscito a leggere la pagina."))
        return Path(out + ".pdf").read_bytes()


class _Signals(QObject):
    done = Signal(int, object, str)


class _Job(QRunnable):
    def __init__(self, job: OcrJob, index: int, shot: scanprep.Capture) -> None:
        super().__init__()
        self.job, self.index, self.shot = job, index, shot

    def run(self) -> None:
        if self.job.cancelled:
            self.job.signals.done.emit(self.index, None, "")
            return
        try:
            self.job.signals.done.emit(self.index, read(self.shot, self.job.langs), "")
        except Exception as exc:
            log.warning("OCR non riuscito", exc_info=True)
            self.job.signals.done.emit(self.index, None, str(exc))


class OcrJob(QObject):
    """Una lettura OCR di più pagine, senza bloccare la finestra."""
    progress = Signal(int, int)
    finished = Signal(int, str)     # pagine riconosciute, errore

    def __init__(self, pdf: PdfDoc, pages: list[int], langs: str, parent=None) -> None:
        super().__init__(parent)
        self.pdf, self.pages, self.langs = pdf, list(pages), langs
        self.results: dict[int, tuple[bytes, pymupdf.Matrix]] = {}
        self.cancelled = False
        self.error = ""
        self._queue = list(pages)
        self._running = self._completed = 0
        self.signals = _Signals(self)
        self.signals.done.connect(self._done)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, min(4, QThreadPool.globalInstance().maxThreadCount())))

    def start(self) -> None:
        pdf = self.pdf
        pdf.require(pymupdf.PDF_PERM_MODIFY, "modificarlo")
        self._feed()

    def _feed(self) -> None:
        # le pagine si disegnano poche alla volta: a 300 dpi pesano parecchio
        while self._queue and self._running < self.pool.maxThreadCount() and not self.cancelled:
            i = self._queue.pop(0)
            shot = scanprep.capture(self.pdf.page(i), DPI)
            self._running += 1
            self.pool.start(_Job(self, i, shot))
        if not self._running:
            self._finish()

    def _done(self, i: int, data, err: str) -> None:
        self._running -= 1
        self._completed += 1
        if data:
            self.results[i] = data
        elif err and not self.error:
            self.error = err
            log.warning("OCR pagina %d: %s", i + 1, err)
        self.progress.emit(self._completed, len(self.pages))
        self._feed()

    def cancel(self) -> None:
        self.cancelled = True

    def _finish(self) -> None:
        if self.cancelled or not self.results:
            self.finished.emit(0, "" if self.cancelled else self.error)
            return
        try:
            apply(self.pdf, self.results)
        except Exception as exc:
            log.exception("OCR non applicato")
            self.finished.emit(0, str(exc))
            return
        self.finished.emit(len(self.results), self.error)


def apply(pdf: PdfDoc, results: dict[int, tuple[bytes, pymupdf.Matrix]]) -> None:
    if max(results) >= pdf.count:
        raise PdfError(tr("Il documento è cambiato durante il riconoscimento: riprova."))
    with pdf.edit(tr("Riconosci testo (OCR)"), None, at=min(results)):
        for i, (data, matrix) in results.items():
            place(pdf.page(i), data, matrix)
