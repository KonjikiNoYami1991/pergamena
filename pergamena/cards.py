"""Smart card e chiavette per la firma, attraverso il driver PKCS#11 del produttore.

Il PIN si manda alla carta una volta per gruppo di file. Dopo un errore non si riprova: quasi tutte le carte si
bloccano al terzo tentativo sbagliato.
"""
from __future__ import annotations

import asyncio
import datetime
import hashlib
import logging
import os
import sys
from pathlib import Path

from . import signing
from .signing import Halt

log = logging.getLogger(__name__)

# Nomi con cui i produttori installano il driver. Bit4id è quello di InfoCert, Aruba, Namirial e delle Camere di
# commercio; seguono CIE, OpenSC, Athena, Gemalto e SafeNet, SafeSign.
WINDOWS = ("bit4xpki.dll", "bit4ipki.dll", "bit4opki.dll", "CIEPKI.dll", "asepkcs.dll", "eTPKCS11.dll",
           "IDPrimePKCS1164.dll", "aetpkss1.dll")
PROGRAMS = ("OpenSC Project/OpenSC/pkcs11/opensc-pkcs11.dll",
            "SafeNet/Authentication/SAC/x64/IDPrimePKCS1164.dll")
MAC = ("/Library/bit4id/pkcs11/libbit4xpki.dylib", "/usr/local/lib/libbit4xpki.dylib",
       "/Library/Bit4id/libbit4idpkcs11.dylib", "/usr/local/lib/bit4xpki.dylib",
       "/Applications/ARUBAKEY/ArubaKey.app/Contents/Resources/libbit4xpki.dylib",
       "/Library/ipzs/libcie-pkcs11.dylib", "/Library/OpenSC/lib/opensc-pkcs11.so", "/usr/local/lib/libeTPkcs11.dylib")
LINUX = ("bit4id/libbit4xpki.so", "bit4id/libbit4ipki.so", "bit4id/libbit4opki.so", "libbit4xpki.so", "libbit4ipki.so",
         "libbit4opki.so", "libcie-pkcs11.so", "opensc-pkcs11.so", "pkcs11/opensc-pkcs11.so", "libASEP11.so",
         "libaseCnsP11.so", "libeTPkcs11.so", "libaetpkss.so.3")
QUALIFIED = bytes.fromhex("060604008e460101")       # id-etsi-qcs-QcCompliance


def drivers(extra: str = "") -> list[str]:
    """I driver installati, più quello scelto a mano."""
    if sys.platform == "win32":
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        programs = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        found = [*(system / n for n in WINDOWS), *(programs / n for n in PROGRAMS)]
    elif sys.platform == "darwin":
        found = [Path(p) for p in MAC]
    else:
        folders = ("/usr/lib", "/usr/lib64", "/usr/local/lib", "/usr/lib/x86_64-linux-gnu",
                   "/usr/lib/aarch64-linux-gnu")
        found = [Path(f) / n for f in folders for n in LINUX]
    out: dict[str, str] = {}
    for path in ([Path(extra)] if extra else []) + found:
        if path.is_file():
            out.setdefault(str(path.resolve()), str(path))
    return list(out.values())


def _load(path: str):
    try:
        import pkcs11
    except ImportError as exc:
        raise Halt("In questa versione di Pergamena manca il supporto per le smart card.") from exc
    try:
        return pkcs11.lib(path)
    except Exception as exc:
        raise Halt(f"Il driver {Path(path).name} non si apre. Deve essere quello a 64 bit.") from exc


def _tokens(library) -> list:
    """Le carte inserite e pronte. Un lettore che dà errore non nasconde gli altri."""
    from pkcs11 import TokenFlag
    from pkcs11.exceptions import PKCS11Error
    out = []
    try:
        slots = library.get_slots(token_present=True)
    except PKCS11Error as exc:
        log.info("nessun lettore: %s", type(exc).__name__)
        return out
    for slot in slots:
        try:
            token = slot.get_token()
            if token.flags & TokenFlag.TOKEN_INITIALIZED:
                out.append((slot, token))
        except PKCS11Error as exc:
            log.info("lettore saltato: %s", type(exc).__name__)
    return out


def _pin(token) -> str:
    """Stato del PIN dichiarato dalla carta: "", low (già un errore), last (ultimo tentativo), locked."""
    from pkcs11 import TokenFlag
    flags = token.flags
    for flag, name in ((TokenFlag.USER_PIN_LOCKED, "locked"), (TokenFlag.USER_PIN_FINAL_TRY, "last"),
                       (TokenFlag.USER_PIN_COUNT_LOW, "low")):
        if flags & flag:
            return name
    return ""


def _objects(session):
    """(certificato, etichetta, id) per ogni certificato leggibile."""
    from asn1crypto import x509
    from pkcs11 import Attribute, ObjectClass
    out = []
    for obj in session.get_objects({Attribute.CLASS: ObjectClass.CERTIFICATE}):
        try:
            cert = x509.Certificate.load(bytes(obj[Attribute.VALUE]))
            cert.native  # noqa: B018 - obbliga a leggerlo tutto
        except Exception as exc:
            log.info("certificato illeggibile sulla carta: %s", type(exc).__name__)
            continue
        out.append((cert, obj[Attribute.LABEL] or "", bytes(obj[Attribute.ID] or b"")))
    return out


def _name(name) -> str:
    data = name.native
    return data.get("common_name") or data.get("organization_name") or name.human_friendly


def describe(cert) -> dict:
    """Ciò che serve per scegliere il certificato e per dire con onestà quanto vale la firma."""
    usage = cert.key_usage_value.native if cert.key_usage_value else set()
    issuer = cert.issuer.native
    cie = "ministero dell'interno" in f"{issuer.get('organization_name', '')} {_name(cert.issuer)}".lower()
    qc = any(e["extn_id"].dotted == "1.3.6.1.5.5.7.1.3" and QUALIFIED in e["extn_value"].native
             for e in cert["tbs_certificate"]["extensions"] or ())
    now = datetime.datetime.now(datetime.UTC)
    return {"sha": hashlib.sha256(cert.dump()).hexdigest(), "name": _name(cert.subject), "issuer": _name(cert.issuer),
            "until": cert.not_valid_after.strftime("%d/%m/%Y"),
            "valid": cert.not_valid_before <= now <= cert.not_valid_after,
            "kind": "cie" if cie else "qualified" if qc and "non_repudiation" in usage else
                    "sign" if "non_repudiation" in usage else "auth"}


def certificates(path: str) -> list[dict]:
    """I certificati di firma sulle carte che questo driver vede. Non serve il PIN."""
    from pkcs11.exceptions import PKCS11Error
    out = []
    for slot, token in _tokens(_load(path)):
        base = {"lib": path, "slot": slot.slot_id, "token": token.label.strip(), "pin": _pin(token),
                "pad": bool(token.flags & _pad())}
        try:
            with token.open() as session:
                out += [{**base, **describe(cert)} for cert, _, _ in _objects(session) if not cert.ca]
        except PKCS11Error as exc:
            log.info("carta saltata: %s", type(exc).__name__)
    real = [c for c in out if c["kind"] != "auth"]
    return sorted(real or out, key=lambda c: (not c["valid"], c["kind"] == "auth"))


def _pad():
    from pkcs11 import TokenFlag
    return TokenFlag.PROTECTED_AUTHENTICATION_PATH


def _reason(exc: Exception, token=None) -> str:
    from pkcs11 import exceptions as e
    if isinstance(exc, (e.PinIncorrect, e.PinInvalid, e.PinLenRange)):
        left = ""
        try:
            left = _pin(token) if token else ""
        except e.PKCS11Error:
            pass
        more = {"last": " Resta un solo tentativo, poi la carta si blocca.",
                "locked": " Ora la carta è bloccata: serve il PUK."}.get(left, "")
        return ("PIN errato: mi sono fermata e non ho riprovato, perché dopo pochi errori la carta si blocca." + more)
    if isinstance(exc, e.PinLocked):
        return "Il PIN è bloccato: si sblocca con il PUK, dal programma del produttore della carta."
    if isinstance(exc, e.PinExpired):
        return "Il PIN è scaduto: cambialo dal programma del produttore della carta."
    if isinstance(exc, (e.TokenNotPresent, e.DeviceRemoved, e.SessionHandleInvalid, e.TokenNotRecognised)):
        return "La carta non c'è più: rimettila nel lettore e firma i file rimasti."
    if isinstance(exc, e.FunctionCancelled):
        return "Operazione annullata sul lettore."
    return f"La carta ha rifiutato l'operazione ({type(exc).__name__})."


class Card(signing.Local):
    """Una carta aperta con il PIN per un gruppo di file."""

    def __init__(self, job: dict, secret: dict) -> None:
        import pkcs11
        from pkcs11 import Attribute, KeyType, Mechanism, ObjectClass
        from pkcs11.exceptions import PKCS11Error
        self.session = None
        found = [(s, t) for s, t in _tokens(_load(job["lib"])) if s.slot_id == job["slot"]]
        if not found:
            raise Halt("Non trovo la carta: controlla che sia inserita e aggiorna l'elenco.")
        slot, self.token = found[0]
        state = _pin(self.token)
        if state == "locked":
            raise Halt("Il PIN è bloccato: si sblocca con il PUK, dal programma del produttore della carta.")
        if state == "last" and not job.get("last_try"):
            raise Halt("Resta un solo tentativo prima del blocco della carta: aggiorna l'elenco e conferma.")
        self.pin = pkcs11.PROTECTED_AUTH if self.token.flags & _pad() else secret.get("pin", "")
        try:
            with self.token.open() as session:      # prima del PIN: se il certificato non c'è, non lo si consuma
                here = _objects(session)
            mine = [o for o in here if hashlib.sha256(o[0].dump()).hexdigest() == job["cert"]]
            if not mine:
                raise Halt("Questa non è la carta di prima: aggiorna l'elenco dei certificati.")
            self.session = self.token.open(user_pin=self.pin)
            cert, name, ident = mine[0]
            query = {Attribute.CLASS: ObjectClass.PRIVATE_KEY}
            keys = list(self.session.get_objects({**query, Attribute.ID: ident})) if ident else []
            keys = keys or (list(self.session.get_objects({**query, Attribute.LABEL: name})) if name else [])
            keys = keys or list(self.session.get_objects(query))
            if len(keys) != 1:
                raise Halt("Non trovo sulla carta la chiave di questo certificato.")
            self.key = keys[0]
            try:
                self.every = bool(self.key[Attribute.ALWAYS_AUTHENTICATE])
            except PKCS11Error:
                self.every = False
            self.ec = self.key.key_type == KeyType.EC
            offered = slot.get_mechanisms()
        except PKCS11Error as exc:
            self.close()
            raise Halt(_reason(exc, self.token)) from None
        except Halt:
            self.close()
            raise
        self.raw = (Mechanism.ECDSA if self.ec else Mechanism.RSA_PKCS) in offered
        super().__init__(signing.key_signer(cert, [c for c, _, _ in here if c is not cert], self._sign))

    async def _sign(self, data: bytes, digest: str) -> bytes:
        return await asyncio.to_thread(self._sign_now, data, digest)

    def _sign_now(self, data: bytes, digest: str) -> bytes:
        from asn1crypto import algos
        from pkcs11 import PROTECTED_AUTH, Mechanism
        from pkcs11.exceptions import PKCS11Error
        from pkcs11.util.ec import encode_ecdsa_signature
        if self.raw:        # l'impronta si calcola qui: alla carta basta il cifrario di base, che hanno tutte
            data = hashlib.new(digest, data).digest()
            if not self.ec:
                data = algos.DigestInfo({"digest_algorithm": {"algorithm": digest}, "digest": data}).dump()
            how = Mechanism.ECDSA if self.ec else Mechanism.RSA_PKCS
        else:
            how = Mechanism[f"{'ECDSA' if self.ec else digest.upper()}_{digest.upper() if self.ec else 'RSA_PKCS'}"]
        # alcune carte vogliono il PIN a ogni firma: è lo stesso, già accettato una volta
        again = {"pin": self.pin} if self.every and self.pin is not PROTECTED_AUTH else {}
        try:
            out = self.key.sign(data, mechanism=how, **again)
        except PKCS11Error as exc:
            raise Halt(_reason(exc, self.token)) from None
        return encode_ecdsa_signature(out) if self.ec else out

    def close(self) -> None:
        self.pin = ""
        session, self.session = self.session, None
        if session is not None:
            try:
                session.close()
            except Exception as exc:
                log.info("chiusura della carta: %s", type(exc).__name__)
