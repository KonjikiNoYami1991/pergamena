"""Finestra di firma digitale: con cosa si firma, quali file, come si vede, e l'esito di ognuno."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QWidget,
)

from . import cards
from .batch import ROLE, _Runner
from .dialogs import FilePick, ProtectDialog, ask
from .engine import PdfError
from .widgets import button, flow, label

APPS = ("gosign", "aruba sign", "arubasign", "aruba firma", "firmacerta", "firma4ng", "dike", "file protector")
WORTH = {
    "qualified": "Certificato qualificato: è una firma digitale, vale come quella sulla carta.",
    "sign": "Certificato di firma, ma non dichiara di essere qualificato: il valore legale dipende da chi l'ha emesso.",
    "cie": "Con la Carta d'identità elettronica la firma è avanzata, non qualificata: non basta per gli atti "
           "dell'articolo 1350, numeri da 1 a 12, del codice civile, come le vendite di immobili. Se la carta è già "
           "abbinata a CieID, il PIN sono solo le ultime 4 cifre.",
    "auth": "Questo certificato serve per accedere ai siti, non per firmare: chi riceve il documento può rifiutarlo.",
}
PINS = {"locked": "Il PIN di questa carta è bloccato: si sblocca con il PUK, dal programma del produttore.",
        "last": "Attenzione: resta un solo tentativo, poi la carta si blocca.",
        "low": "La carta segnala che l'ultimo PIN inserito era sbagliato."}


def programs() -> list[tuple[str, str]]:
    """Programmi di firma dei provider installati su questo computer: nome e come aprirli."""
    if sys.platform == "win32":
        menu = "Microsoft/Windows/Start Menu/Programs"
        roots = [Path(os.environ.get(k, "")) / menu for k in ("ProgramData", "APPDATA")]
        found = [p for r in roots if r.is_dir() for p in r.rglob("*.lnk")]
    elif sys.platform == "darwin":
        found = list(Path("/Applications").glob("*.app")) + list((Path.home() / "Applications").glob("*.app"))
    else:
        roots = ("/usr/share/applications", "/usr/local/share/applications",
                 str(Path.home() / ".local/share/applications"))
        found = [p for r in roots for p in Path(r).glob("*.desktop")]
    names = {}
    for path in sorted(found):
        low = path.stem.lower()
        if any(a in low for a in APPS) and not any(w in low for w in ("uninstall", "disinstalla", "rimuovi")):
            names.setdefault(path.stem, str(path))
    return list(names.items())


def hand_over(program: str, files: list[str]) -> None:
    """Apre i file nel programma del provider."""
    try:
        if sys.platform == "win32":
            os.startfile(program, "open", subprocess.list2cmdline(files))
        elif sys.platform == "darwin":
            subprocess.Popen(["/usr/bin/open", "-a", program, *files])
        else:
            command = [program]
            if program.endswith(".desktop"):
                lines = Path(program).read_text(encoding="utf-8", errors="replace").splitlines()
                line = next(x for x in lines if x.startswith("Exec="))
                command = [w for w in shlex.split(line[5:]) if not w.startswith("%")]
            subprocess.Popen([*command, *files], start_new_session=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    except (OSError, ValueError, StopIteration) as exc:
        raise PdfError(f"Non riesco ad aprire {Path(program).stem}: {exc}") from exc


class SignDialog(_Runner):
    ICON = ("signature", "sign")
    PLACES = (("In basso a destra", (1, 1)), ("In basso a sinistra", (0, 1)), ("In alto a destra", (1, 0)),
              ("In alto a sinistra", (0, 0)), ("Firma invisibile", None))
    WAYS = (("Smart card o chiavetta USB", "card"), ("Firma remota Aruba", "aruba"),
            ("Firma remota di altri provider (CSC)", "csc"), ("Programma del provider (GoSign, Aruba Sign…)", "app"),
            ("Certificato in un file (.p12, .pfx)", "p12"))

    def __init__(self, parent, settings, files: list[str], *, page: int = 0, hand=None,
                 passwords: dict[str, str] | None = None) -> None:
        super().__init__(parent, "Firma digitale", "Gli originali non cambiano. PIN, password e codici servono solo "
                         "per questa firma: non vengono salvati.", "Firma", width=620)
        self.settings, self.hand_maker, self.passwords = settings, hand, passwords or {}
        self.made: list[str] = []
        self.failed: list[int] = []
        self.found: list[dict] = []
        self.queue: list[str] = []
        self.folder, self.current, self.stage = "", page, "ask"
        get = settings.get

        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setAccessibleName("File da firmare")
        self.list.setWordWrap(True)
        self.files = QWidget()
        column = QHBoxLayout(self.files)
        column.setContentsMargins(0, 0, 0, 0)
        self.tools = flow(button("Aggiungi file…", icon="plus", slot=self._add),
                          button("Aggiungi una cartella…", icon="folder-open", slot=self._add_folder),
                          button("Togli", icon="trash-2", slot=self._remove))
        self.outer.insertWidget(2, self.list)
        self.outer.insertWidget(3, self.tools)

        self.way = QComboBox()
        for text, key in self.WAYS:
            self.way.addItem(text, key)
        self.row("Con cosa firmi", self.way)

        # carta
        self.cert = QComboBox()
        self.cert.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cert.setMinimumContentsLength(24)
        self.row("Certificato sulla carta", self.cert)
        self.card_tools = flow(button("Cerca di nuovo", icon="rotate-cw", slot=self.scan),
                               button("Altro driver…", icon="folder-open", slot=self._driver,
                                      tip="Se la carta non compare: indica il file PKCS#11 del produttore"))
        self.form.addRow("", self.card_tools)
        self.about = label("", "small", True)
        self.form.addRow("", self.about)
        # Aruba, CSC
        self.user = self.row("Nome utente Aruba", QLineEdit(get("aruba_user")))
        self.user.setPlaceholderText("Come nel pannello, anche nome@dominio")
        self.url = self.row("Indirizzo del servizio", QLineEdit(get("csc_url")))
        self.url.setPlaceholderText("https://… come indicato dal provider")
        self.client = self.row("Nome utente o Client ID", QLineEdit(get("csc_user")))
        self.password = self.row("Password", ProtectDialog._pw())
        self.signer = self.row("Codice di chi firma (se richiesto)", QLineEdit(get("csc_signer")))
        self.credential = self.row("Certificato da usare (se più d'uno)", QLineEdit(get("csc_credential")))
        # file
        self.file = FilePick("File del certificato", "Certificati (*.p12 *.pfx);;Tutti i file (*)")
        self.row("File del certificato", self.file)
        self.pin = self.row("PIN", ProtectDialog._pw())
        self.otp = self.row("Codice OTP", ProtectDialog._pw(), "Il codice usa e getta dell'app o del dispositivo")
        self.code = button("Mandami il codice", icon="download", slot=self._send)
        self.form.addRow("", self.code)
        # programma del provider
        self.app = QComboBox()
        for name, path in programs():
            self.app.addItem(name, path)
        if get("sign_app") and self.app.findData(get("sign_app")) < 0:
            self.app.addItem(Path(get("sign_app")).stem, get("sign_app"))
        self.app.setCurrentIndex(max(0, self.app.findData(get("sign_app"))))
        self.row("Programma", self.app)
        self.app_tools = flow(button("Scegli il programma…", icon="folder-open", slot=self._program))
        self.form.addRow("", self.app_tools)
        self.why = label("", "small", True)
        self.form.addRow("", self.why)

        self.format = QComboBox()
        self.format.addItem("PDF firmato (PAdES): si apre ovunque", "pdf")
        self.format.addItem("Busta .p7m (CAdES): per qualsiasi file", "p7m")
        self.row("Risultato", self.format)
        self.place = QComboBox()
        for name, _ in self.PLACES:
            self.place.addItem(name)
        self.row("Riquadro della firma", self.place)
        self.where = QWidget()
        line = QHBoxLayout(self.where)
        line.setContentsMargins(0, 0, 0, 0)
        self.page = QComboBox()
        for text, key in (("Ultima", "last"), ("Prima", "first"), ("Numero", "number")):
            self.page.addItem(text, key)
        self.page.setAccessibleName("Pagina del riquadro")
        self.number = QSpinBox()
        self.number.setRange(1, 99999)
        self.number.setValue(page + 1)
        self.number.setAccessibleName("Numero della pagina")
        line.addWidget(self.page, 1)
        line.addWidget(self.number)
        self.where.setFocusProxy(self.page)
        self.row("Pagina", self.where)
        self.where.setAccessibleName("")
        self.hand = QCheckBox("Metti nel riquadro la mia firma a mano")
        self.form.addRow("", self.hand)
        self.more = QCheckBox("Motivo, luogo, marca temporale e lungo termine")
        self.form.addRow("", self.more)
        self.reason = self.row("Motivo", QLineEdit())
        self.location = self.row("Luogo", QLineEdit())
        self.tsa = self.row("Marca temporale", QLineEdit(get("tsa_url")),
                            "Indirizzo di un servizio RFC 3161: attesta data e ora della firma")
        self.tsa.setPlaceholderText("Indirizzo del servizio, se ne hai uno")
        self.tsa_user = self.row("Utente della marca (se richiesto)", QLineEdit(get("tsa_user")))
        self.tsa_password = self.row("Password della marca", ProtectDialog._pw())
        self.ltv = QCheckBox("Valida a lungo termine: aggiunge i controlli sul certificato (serve la rete)")
        self.form.addRow("", self.ltv)
        self.more.setChecked(bool(get("tsa_url")))
        for w in (self.bar, self.state):
            self.outer.insertWidget(self.outer.count() - 1, w)

        self.way.setCurrentIndex(max(0, self.way.findData(get("sign_way"))))
        self.format.setCurrentIndex(max(0, self.format.findData(get("sign_format"))))
        self.page.setCurrentIndex(2 if len(files) == 1 else 0)     # molti file: ognuno ha la sua ultima pagina
        for box in (self.way, self.format, self.page, self.place):
            box.currentIndexChanged.connect(self._sync)
        self.cert.currentIndexChanged.connect(self._explain)
        self.more.toggled.connect(self._sync)
        self.watch = QTimer(self, interval=1500, timeout=self._look)
        self.slow = QTimer(self, interval=20_000, singleShot=True, timeout=self._stuck)
        self.add(files)
        self._sync()

    # --- cosa si vede
    def _sync(self) -> None:
        way, pdf = self.way.currentData(), self.format.currentData() == "pdf"
        inside = way != "app"
        shown = {
            self.cert: way == "card", self.card_tools: way == "card", self.about: way == "card",
            self.user: way == "aruba", self.url: way == "csc", self.client: way == "csc",
            self.password: way in ("aruba", "csc"), self.signer: way == "csc", self.credential: way == "csc",
            self.file: way == "p12", self.pin: way in ("card", "csc", "p12"), self.otp: way in ("aruba", "csc"),
            self.code: way == "csc", self.app: way == "app", self.app_tools: way == "app",
            self.why: way in ("aruba", "csc", "app"), self.format: inside, self.place: inside and pdf,
            self.where: inside and pdf and self.PLACES[self.place.currentIndex()][1] is not None,
            self.hand: inside and pdf and self.hand_maker is not None and way != "aruba"
            and self.PLACES[self.place.currentIndex()][1] is not None,
            self.more: inside,
        }
        more = inside and self.more.isChecked()
        shown |= {self.reason: more and pdf, self.location: more and pdf, self.tsa: more, self.tsa_user: more,
                  self.tsa_password: more, self.ltv: more and pdf}
        for w, visible in shown.items():
            self.form.setRowVisible(w, visible)
        self.number.setVisible(self.page.currentData() == "number")
        self.form.labelForField(self.pin).setText("Password del certificato" if way == "p12" else "PIN")
        self.pin.setAccessibleName("Password del certificato" if way == "p12" else "PIN")
        self.why.setText({
            "aruba": "I documenti vanno ad Aruba, che li restituisce firmati: li controllo prima di salvarli. Un "
                     "codice basta per tutti i file dell'elenco. Metodo provato da altri su account personali, non "
                     "garantito da Aruba.",
            "csc": "Per InfoCert, Namirial, Intesi e gli altri provider con interfaccia CSC. Servono le credenziali di "
                   "integrazione che il provider rilascia su richiesta: quelle di GoSign non bastano. Al provider "
                   "arrivano solo le impronte dei file.",
            "app": "Apro i file nel programma del tuo provider, per esempio GoSign per InfoCert. Firmi lì e io aspetto "
                   "il risultato nella stessa cartella, poi lo controllo.",
        }.get(way, ""))
        if way == "card" and not self.found and self.stage == "ask" and self.isVisible():
            self.scan()
        self._explain()
        self._count()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.way.currentData() == "card" and not self.found and not self.proc:
            QTimer.singleShot(0, self.scan)

    def _count(self) -> None:
        if self.stage != "ask":
            return
        n = self.list.count()
        verb = "Apri nel programma" if self.way.currentData() == "app" else "Firma"
        self.ok.setText(f"{verb} {n} file" if n > 1 else verb)
        self.list.setFixedHeight(min(190, 16 + 30 * max(1, n)))

    # --- file
    def add(self, paths: list[str]) -> None:
        have = {self.list.item(k).data(ROLE) for k in range(self.list.count())}
        for path in paths:
            if path not in have:
                item = QListWidgetItem(os.path.basename(path))
                item.setData(ROLE, path)
                item.setToolTip(path)
                self.list.addItem(item)
        self._count()

    def _add(self) -> None:
        kinds = "PDF (*.pdf);;Tutti i file (*)" if self.format.currentData() == "pdf" else "Tutti i file (*)"
        self.add(QFileDialog.getOpenFileNames(self, "Aggiungi file", str(Path.home()), kinds)[0])

    def _add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Aggiungi i PDF di una cartella", str(Path.home()))
        if folder:
            self.add([str(p) for p in sorted(Path(folder).iterdir()) if p.suffix.lower() == ".pdf" and p.is_file()])

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))
        self._count()

    # --- carte: un processo per ogni driver, così uno difettoso non chiude Pergamena né nasconde gli altri
    def scan(self) -> None:
        if self.proc:
            return
        self.found, self.queue = [], cards.drivers(self.settings.get("sign_driver"))
        self.trouble = ""
        self.cert.clear()
        self.card_tools.setEnabled(False)
        self.about.setText("Cerco carte e chiavette…")
        self._next_driver()

    def _next_driver(self) -> None:
        if not self.queue:
            self._scanned()
            return
        path = self.queue.pop(0)
        self.slow.start()

        def line(text: str) -> None:
            if text.startswith("["):
                seen = {c["sha"] for c in self.found}
                self.found += [c for c in json.loads(text) if c["sha"] not in seen]

        def end(code: int, err: str) -> None:
            self.slow.stop()
            if code:
                self.trouble = err if code == 3 else f"Il driver {Path(path).name} si è chiuso con un errore."
            self._next_driver()
        self.launch(["certs", path], ["{}"], line, end)

    def _stuck(self) -> None:
        self.halt()
        self.trouble = "Un driver non risponde: stacca e rimetti la carta."
        self._next_driver()

    def _scanned(self) -> None:
        self.card_tools.setEnabled(True)
        self.found.sort(key=lambda c: (not c["valid"], c["kind"] == "auth"))
        for c in self.found:
            when = "fino al" if c["valid"] else "SCADUTO il"
            self.cert.addItem(f"{c['name']}, {when} {c['until']} ({c['issuer']})", c)
        self._explain()

    def _explain(self) -> None:
        c = self.cert.currentData()
        if c:
            self.about.setText(" ".join(t for t in (PINS.get(c["pin"], ""), WORTH[c["kind"]]) if t))
            self.pin.setEnabled(not (c["pad"] and self.way.currentData() == "card"))
            self.pin.setPlaceholderText("Lo scrivi sul lettore" if c["pad"] else "")
            return
        self.pin.setEnabled(True)
        self.pin.setPlaceholderText("")
        if self.proc is None and self.way.currentData() == "card":
            drivers = cards.drivers(self.settings.get("sign_driver"))
            self.about.setText(getattr(self, "trouble", "") or (
                "Nessuna carta trovata. Inseriscila e premi «Cerca di nuovo»." if drivers else
                "Non trovo il driver della carta. Installa il programma del tuo provider (per InfoCert e Aruba è il "
                "driver Bit4id), oppure indica il file con «Altro driver…»."))

    def _driver(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Driver PKCS#11 della carta", str(Path.home()),
                                              "Driver (*.dll *.so *.so.* *.dylib);;Tutti i file (*)")
        if path:
            self.settings.set("sign_driver", path)
            self.scan()

    def _program(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Programma di firma", str(Path.home()))
        if path:
            self.app.addItem(Path(path).stem, path)
            self.app.setCurrentIndex(self.app.count() - 1)

    # --- firma
    def check(self) -> None:
        way, pdf = self.way.currentData(), self.format.currentData() == "pdf"
        paths = [self.list.item(k).data(ROLE) for k in range(self.list.count())]
        if not paths:
            raise PdfError("Aggiungi almeno un file da firmare.")
        if way != "app" and pdf and any(not p.lower().endswith(".pdf") for p in paths):
            raise PdfError("Solo i PDF possono diventare PDF firmati. Per gli altri file scegli la busta .p7m.")
        need = {"card": [], "aruba": [(self.user, "il nome utente"), (self.password, "la password"),
                                      (self.otp, "il codice OTP")],
                "csc": [(self.url, "l'indirizzo del servizio"), (self.client, "il nome utente o Client ID"),
                        (self.password, "la password")], "app": [], "p12": []}[way]
        for field, what in need:
            if not field.text().strip():
                field.setFocus()
                raise PdfError(f"Scrivi {what}.")
        if way == "p12" and not os.path.isfile(self.file.edit.text()):
            raise PdfError("Scegli il file del certificato (.p12 o .pfx).")
        if way == "app" and not self.app.currentData():
            raise PdfError("Non trovo programmi di firma: sceglilo con «Scegli il programma…».")
        if way == "card":
            c = self.cert.currentData()
            if not c:
                raise PdfError("Inserisci la carta e scegli il certificato.")
            if c["pin"] == "locked":
                raise PdfError(PINS["locked"])
            if not c["valid"]:
                raise PdfError("Questo certificato è scaduto: una firma fatta ora non varrebbe.")
            if not c["pad"] and not self.pin.text():
                self.pin.setFocus()
                raise PdfError("Scrivi il PIN della carta.")
        tsa = self.tsa.text().strip() if self.more.isChecked() else ""
        if way != "app" and self.more.isChecked():
            if tsa and not tsa.lower().startswith(("http://", "https://")):
                raise PdfError("L'indirizzo della marca temporale deve iniziare con http:// o https://.")
            if tsa and way == "aruba" and not pdf:
                raise PdfError("Con la firma remota Aruba la marca sulle buste .p7m si attiva dal pannello di Aruba: "
                               "qui lascia vuoto l'indirizzo.")
            if pdf and self.ltv.isChecked() and not tsa:
                raise PdfError("Per la validità a lungo termine serve una marca temporale: scrivi l'indirizzo.")

    def _submit(self) -> None:
        if self.stage == "done":
            self.accept()
            return
        try:
            self.check()
            self._begin()
        except PdfError as exc:
            self._wrong(str(exc))

    def _wrong(self, text: str) -> None:
        self.error.setText(text)
        self.error.show()
        self.body.ensureWidgetVisible(self.error)

    def _begin(self) -> None:
        self.error.hide()
        way = self.way.currentData()
        paths = [self.list.item(k).data(ROLE) for k in range(self.list.count())]
        if way == "app":
            self._remember()
            hand_over(self.app.currentData(), paths)
            self._wait(paths)
            return
        chosen = self.cert.currentData() if way == "card" else None
        last = bool(chosen and chosen["pin"] == "last")
        if last and not ask(self, "Resta un solo tentativo", "Se questo PIN è sbagliato la carta si blocca e servirà "
                            "il PUK. Continua solo se ne hai la certezza.", "Il PIN è giusto", danger=True):
            return
        out = ""
        if not self.folder:
            if len(paths) == 1:
                out = self.ask_out(paths[0])
            else:
                self.folder = QFileDialog.getExistingDirectory(self, "Dove mettere i file firmati",
                                                               str(Path(paths[0]).parent))
            if not out and not self.folder:
                return
        self.todo = self.failed or list(range(len(paths)))
        self._remember()
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        page = self.page.currentData()
        corner = self.PLACES[self.place.currentIndex()][1]
        more = self.more.isChecked()
        picture = ""
        if corner and self.hand_maker and self.hand.isChecked() and way != "aruba":
            picture = str(Path(self.tmp.name) / "firma.pdf")
            self.hand_maker(picture)
        fmt = self.format.currentData()
        job = {"kind": way, "format": fmt, "folder": self.folder,
               "files": [{"src": paths[n], **({"out": out} if out else {})} for n in self.todo],
               "page": self.number.value() - 1 if page == "number" else page, "corner": corner, "picture": picture,
               "reason": self.reason.text() if more else "", "location": self.location.text() if more else "",
               "tsa": self.tsa.text().strip() if more else "", "tsa_user": self.tsa_user.text().strip() if more else "",
               "ltv": more and fmt == "pdf" and self.ltv.isChecked(), "trusted": self.settings.trusted_certs(),
               **self._account()}
        if chosen:
            job |= {"lib": chosen["lib"], "slot": chosen["slot"], "cert": chosen["sha"], "last_try": last}
        listing = Path(self.tmp.name) / "firma.json"
        listing.write_text(json.dumps(job), encoding="utf-8")
        secret = {"pin": self.password.text() if way == "aruba" else self.pin.text(), "password": self.password.text(),
                  "otp": self.otp.text().strip(), "tsa": self.tsa_password.text() if more else "",
                  "pdfs": self.passwords}
        self.pin.clear()
        self.otp.clear()
        self._busy(True)
        self.bar.setRange(0, len(self.todo))
        self.bar.setValue(0)
        self.bar.show()
        self.tell("Firmo…" if len(self.todo) == 1 else f"Firmo {len(self.todo)} file…")
        self.seen: dict[int, dict] = {}
        self.launch(["sign", str(listing)], [json.dumps(secret)], self._line, self._end)

    def ask_out(self, source: str) -> str:
        """Dove salvare quando il file è uno solo."""
        p7m = self.format.currentData() == "p7m"
        name = f"{Path(source).name}.p7m" if p7m else f"{Path(source).stem}_firmato.pdf"
        out, _ = QFileDialog.getSaveFileName(self, "Salva copia firmata", str(Path(source).parent / name),
                                             "Busta firmata (*.p7m)" if p7m else "PDF (*.pdf)")
        if out and Path(out).resolve() == Path(source).resolve():
            raise PdfError("Scegli un nome diverso dall'originale.")
        return out

    def _account(self) -> dict:
        way = self.way.currentData()
        if way == "aruba":
            return {"user": self.user.text().strip()}
        if way == "csc":
            return {"url": self.url.text().strip(), "user": self.client.text().strip(),
                    "signer_id": self.signer.text().strip(), "credential": self.credential.text().strip()}
        return {"p12": self.file.edit.text()} if way == "p12" else {}

    def _remember(self) -> None:
        for key, value in (("sign_way", self.way.currentData()), ("sign_format", self.format.currentData()),
                           ("aruba_user", self.user.text().strip()), ("csc_url", self.url.text().strip()),
                           ("csc_user", self.client.text().strip()), ("csc_signer", self.signer.text().strip()),
                           ("csc_credential", self.credential.text().strip()), ("tsa_url", self.tsa.text().strip()),
                           ("tsa_user", self.tsa_user.text().strip()), ("sign_app", self.app.currentData() or "")):
            self.settings.set(key, value)

    def _send(self) -> None:
        if self.proc:
            return
        self.error.hide()
        for field in (self.url, self.client, self.password):
            if not field.text().strip():
                self._wrong("Prima scrivi indirizzo, nome utente e password.")
                return
        self.tmp = tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True)
        listing = Path(self.tmp.name) / "codice.json"
        listing.write_text(json.dumps(self._account()), encoding="utf-8")
        self.tell("Chiedo il codice…")

        def end(code: int, err: str) -> None:
            self.tmp.cleanup()
            self.tell("" if code else "Codice inviato: scrivilo qui sopra.")
            if code:
                self._wrong(err or "Il codice non è partito.")
            else:
                self.otp.setFocus()
        self.launch(["code", str(listing)], [json.dumps({"password": self.password.text()})], lambda _: None, end)

    def _busy(self, on: bool) -> None:
        for k in range(self.form.count()):
            w = self.form.itemAt(k).widget()
            if w:
                w.setEnabled(not on)
        self.tools.setEnabled(not on)
        self.ok.setEnabled(not on)
        self.cancel.setText("Interrompi" if on else "Annulla" if not self.made else "Chiudi")

    def _line(self, text: str) -> None:
        if not text.startswith("{"):
            return
        said = json.loads(text)
        n = self.todo[said["n"]]
        self.seen[n] = said
        self._mark(n, said)
        self.bar.setValue(len(self.seen))
        if "out" in said:
            self.made.append(said["out"])
        self.tell(f"Fatti {len(self.seen)} di {len(self.todo)}.")

    def _mark(self, n: int, said: dict) -> None:
        item = self.list.item(n)
        name = os.path.basename(item.data(ROLE))
        if "error" in said:
            item.setText(f"✕ {name}: {said['error']}")
        else:
            note = f"! {name}: {said['note']}" if said["note"] else f"✓ {name}: firmato da {said['who']}"
            item.setText(note)

    def _end(self, code: int, err: str) -> None:
        self.tmp.cleanup()
        self._busy(False)
        self._explain()
        self.bar.hide()
        self.failed = [n for n in self.todo if "out" not in self.seen.get(n, {})]
        for n in self.failed:
            if n not in self.seen:
                self.list.item(n).setText(f"– {os.path.basename(self.list.item(n).data(ROLE))}: non ancora firmato")
        if code:
            self._wrong(err.splitlines()[-1] if code == 3 and err else "La firma si è interrotta: il driver della "
                        "carta o la connessione hanno avuto un problema.")
            if self.way.currentData() == "card":        # lo stato del PIN può essere cambiato
                self.scan()
        if self.list.count() == 1 and self.made:
            self.accept()
            return
        self.list.setFixedHeight(190)
        done, total = self.list.count() - len(self.failed), self.list.count()
        if self.made:
            self.outer.removeWidget(self.tools)
            self.tools.hide()
        if not self.failed:
            self.stage = "done"
            self.tell(f"Firmati tutti i {total} file.")
            self.ok.setText("Chiudi")
            self.cancel.hide()
            for k in range(self.form.rowCount()):
                self.form.setRowVisible(k, False)
        else:
            if total > 1:
                self.tell(f"Firmati {done} file su {total}. Il motivo degli altri è accanto al nome.")
                self.ok.setText(f"Riprova {len(self.failed)} file")
                self.tools.setEnabled(False)            # l'elenco ormai corrisponde agli esiti
            else:
                self.tell("")
                if not code:
                    self._wrong(self.seen[0]["error"] if self.seen else "La firma non è riuscita.")
                self.failed = []
        if self.made and not hasattr(self, "opener"):
            self.opener = button("Apri la cartella dei file firmati", icon="folder-open",
                                 slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder)))
            self.outer.addWidget(self.opener)

    # --- consegna a un altro programma
    def _wait(self, paths: list[str]) -> None:
        self.stage, self.since, self.expected = "wait", time.time() - 1, dict.fromkeys(paths, "")
        self.sizes: dict[str, int] = {}
        self._busy(True)
        self.cancel.setText("Smetti di aspettare")
        self.tell("Firma nell'altro programma e salva nella stessa cartella: appena vedo il file firmato lo apro.")
        self.watch.start()

    def _look(self) -> None:
        """Un file nuovo che comincia come l'originale, non cresce più e contiene una firma."""
        for n, (source, have) in enumerate(self.expected.items()):
            if have:
                continue
            here = Path(source)
            try:
                found = [p for p in here.parent.iterdir() if p.name.startswith(here.stem) and p != here
                         and p.suffix.lower() in (".pdf", ".p7m") and p.stat().st_mtime >= self.since]
                for p in found:
                    size = p.stat().st_size
                    if size and self.sizes.get(str(p)) == size and (
                            p.suffix.lower() == ".p7m" or b"/ByteRange" in p.read_bytes()):
                        self.expected[source] = str(p)
                        self.made.append(str(p))
                        self.list.item(n).setText(f"✓ {here.name}: firmato, è {p.name}")
                        break
                    self.sizes[str(p)] = size
            except OSError:
                continue
        if all(self.expected.values()):
            self.watch.stop()
            if len(self.expected) == 1:
                self.accept()
                return
            self.stage = "done"
            self.tell(f"Trovati tutti i {len(self.expected)} file firmati.")
            self.ok.setText("Chiudi")
            self.ok.setEnabled(True)
            self.cancel.hide()

    def reject(self) -> None:
        self.watch.stop()
        self.slow.stop()
        self.queue = []
        super().reject()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and self.proc and self.stage == "ask" and self.bar.isVisible():
            return                      # Esc premuto per sbaglio non interrompe una firma
        super().keyPressEvent(e)
