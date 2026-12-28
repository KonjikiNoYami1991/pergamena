"""Firma remota: la chiave sta presso il provider e si sblocca con password e codice usa e getta.

- Aruba: servizio ARSS, lo stesso protocollo SOAP usato dai programmi dei clienti aziendali. Il documento va ad Aruba,
  che lo restituisce firmato. I dettagli che la documentazione non dice (dominio, certID, sessioni) vengono dalle prove
  pubblicate da github.com/diegofanesi/aruba-firma-digitale-remota-otp (licenza MIT).
- CSC: lo standard del Cloud Signature Consortium, offerto da InfoCert, Namirial, Intesi e altri a chi ha le
  credenziali di integrazione. Al provider arrivano solo le impronte.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import __version__, signing
from .engine import PdfError
from .signing import Halt

log = logging.getLogger(__name__)
ARSS = "https://arss.arubapec.it/ArubaSignService/ArubaSignService"
LIMIT = 200_000_000
OIDS = {"sha256": "2.16.840.1.101.3.4.2.1", "sha384": "2.16.840.1.101.3.4.2.2", "sha512": "2.16.840.1.101.3.4.2.3"}


class _Stay(urllib.request.HTTPRedirectHandler):
    """Password e documenti non seguono i rinvii verso un altro indirizzo."""
    def redirect_request(self, *args):
        return None


def _ssl() -> ssl.SSLContext:
    import certifi
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def post(url: str, body: bytes, headers: dict, timeout: int = 60) -> bytes:
    """Una sola richiesta, mai ripetuta."""
    request = urllib.request.Request(url, data=body, headers={"User-Agent": f"Pergamena/{__version__}", **headers})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ssl()), _Stay())
    with opener.open(request, timeout=timeout) as answer:
        data = answer.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise OSError("risposta troppo grande")
    return data


def _secure(url: str) -> str:
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost") or not parts.hostname:
        raise Halt("L'indirizzo del servizio deve iniziare con https://.")
    return url.strip().rstrip("/")


# --- Aruba

class Aruba:
    """Una sessione ARSS: un solo codice OTP per tutto il gruppo."""
    together = 1

    def __init__(self, job: dict, secret: dict) -> None:
        self.url = _secure(job.get("url") or ARSS)
        user, _, domain = job["user"].strip().partition("@")
        self.who = {"typeOtpAuth": domain or job.get("domain") or "firma", "user": user,
                    "userPWD": secret.get("pin", "")}
        self.session = ""
        self.cert = self._certificate()     # solo password: se è sbagliata, il codice OTP non si spreca
        answer = self._call("opensession", {"Identity": {"otpPwd": secret.get("otp", ""), "typeHSM": "COSIGN",
                                                         **self.who}})
        text = (answer.text or "").strip() if answer is not None else ""
        if not re.fullmatch(r"[\w.:-]{16,256}", text):
            code = re.search(r"\b\d{4}\b", text)
            raise self._error(code.group() if code else "", text)
        self.session = text

    @staticmethod
    def _error(code: str, text: str) -> PdfError:
        """Halt se riguarda l'account o la sessione, altrimenti un errore del solo documento."""
        said, clean = text.lower(), " ".join(text.split())[:160]
        if code == "0004" or "otp" in said:
            return Halt("Aruba non ha accettato il codice OTP: è sbagliato, scaduto, già usato oppure l'account è "
                        "bloccato. Mi sono fermata: usa un codice nuovo e controlla l'ora del telefono.")
        if code == "0030" or "domain" in said or "dominio" in said:
            return Halt("Aruba non riconosce il dominio dell'account. Di solito è «firma»: se la firma te l'ha data un "
                        "ente, scrivi nome@dominio come nel suo pannello.")
        if any(w in said for w in ("password", "credential", "credenzial", "user", "utente", "login")):
            return Halt("Aruba non ha accettato nome utente o password. Non ho riprovato, per non bloccare l'account.")
        if "session" in said or "sessione" in said:
            return Halt("La sessione con Aruba è scaduta: per i file rimasti serve un codice nuovo.")
        number = f" ({code})" if code else ""
        return PdfError(f"Aruba ha risposto con un errore{number}: {clean or 'senza spiegazioni'}")

    def _call(self, name: str, args: dict):
        """Una chiamata SOAP. Restituisce l'elemento <return>."""
        from lxml import etree
        soap, ns = "http://schemas.xmlsoap.org/soap/envelope/", "http://arubasignservice.arubapec.it/"
        root = etree.Element(f"{{{soap}}}Envelope", nsmap={"s": soap, "a": ns})
        call = etree.SubElement(etree.SubElement(root, f"{{{soap}}}Body"), f"{{{ns}}}{name}")

        def fill(parent, values: dict) -> None:
            for key, value in values.items():
                child = etree.SubElement(parent, key)
                if isinstance(value, dict):
                    fill(child, value)
                elif isinstance(value, bytes):
                    child.text = base64.b64encode(value).decode()
                else:
                    child.text = str(value).lower() if isinstance(value, bool) else str(value)
        try:
            fill(call, args)
        except ValueError:
            raise Halt("Nome utente, password o testo contengono un carattere non ammesso.") from None
        body = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
        try:
            data = post(self.url, body, {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": '""'}, 180)
        except urllib.error.HTTPError as exc:
            data = exc.read(1_000_000)
            if b"Envelope" not in data:
                raise Halt(f"Il servizio di firma Aruba risponde con un errore ({exc.code}).") from None
        except OSError as exc:
            raise Halt(f"Il servizio di firma Aruba non risponde: controlla la connessione. ({exc})") from None
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, huge_tree=True)
        try:
            tree = etree.fromstring(data, parser)
        except etree.XMLSyntaxError:
            raise Halt("Il servizio di firma Aruba ha dato una risposta che non capisco.") from None
        fault = tree.findtext(".//faultstring")
        if fault is not None:
            raise self._error("", fault)
        return tree.find(".//return")

    def _good(self, answer):
        if answer is None:
            raise Halt("Il servizio di firma Aruba ha dato una risposta vuota.")
        if (answer.findtext("status") or "").strip() != "OK":
            raise self._error((answer.findtext("return_code") or "").strip(), answer.findtext("description") or "")
        return answer

    def _certificate(self) -> str:
        from asn1crypto import x509

        from .cards import describe
        answer = self._good(self._call("listCert", {"Identity": {"typeHSM": "COSIGN", **self.who}}))
        found = []
        for item in (*answer.findall("app1"), *answer.findall("app2")):
            try:
                cert = x509.Certificate.load(base64.b64decode(item.findtext("value") or ""))
                about = describe(cert)
                found.append((about["valid"], cert.not_valid_after, item.findtext("id") or "", about["name"]))
            except Exception as exc:
                log.info("certificato Aruba saltato: %s", type(exc).__name__)
        good = [f for f in found if f[0] and f[2]]
        if not good:
            raise Halt("Il tuo account Aruba non ha un certificato di firma valido: forse è scaduto.")
        self.name = max(good)[3]
        return max(good)[2]

    def _request(self, data: bytes) -> dict:
        return {"binaryinput": data, "certID": self.cert, "identity": {"typeHSM": "COSIGN", **self.who},
                "requiredmark": False, "session_id": self.session, "transport": "BYNARYNET"}

    def _output(self, answer) -> bytes:
        try:
            out = base64.b64decode(self._good(answer).findtext("binaryoutput") or "")
        except ValueError:
            out = b""
        if not out:
            raise PdfError("Aruba ha risposto senza il documento firmato")
        return out

    def expect(self, count: int) -> None: ...

    def drop(self) -> None: ...

    async def pdf(self, data: bytes, look: dict, password: str, stamper) -> bytes:
        args = {"SignRequestV2": self._request(data)}
        if look.get("box"):
            x0, y0, x1, y1 = look["seen"]
            args["Apparence"] = {"leftx": x0, "lefty": y0, "location": look["location"], "page": look["page"] + 1,
                                 "reason": look["reason"], "rightx": x1, "righty": y1,
                                 "testo": f"Firmato digitalmente da\n{self.name}",
                                 "bShowDateTime": True}
        args["pdfprofile"] = "PADESBES"
        if password:
            args["password"] = password
        out = self._output(await asyncio.to_thread(self._call, "pdfsignatureV2", args))
        return await _stamped(out, password, stamper) if stamper else out

    async def p7m(self, data: bytes, stamper) -> bytes:
        return self._output(await asyncio.to_thread(self._call, "pkcs7signV2", {
            "SignRequestV2": self._request(data), "detached": False, "returnder": True}))

    def close(self) -> None:
        session, self.session = self.session, ""
        if session:
            try:
                self._call("closesession", {"Identity": {"typeHSM": "COSIGN", **self.who}, "sessionid": session})
            except Halt as exc:
                log.info("sessione Aruba non chiusa: %s", type(exc).__name__)


async def _stamped(data: bytes, password: str, stamper) -> bytes:
    """Aggiunge a un PDF già firmato una marca temporale su tutto il documento."""
    import io

    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign.signers import PdfTimeStamper
    writer = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
    if writer.prev.encrypted:
        writer.encrypt(password.encode())
        signing._allow_direct_encrypt(writer)
    out = await PdfTimeStamper(stamper).async_timestamp_pdf(writer, "sha256")
    out.seek(0)
    return out.read()


# --- Cloud Signature Consortium

class Service:
    """Le chiamate comuni: accesso, elenco dei certificati, dati di uno."""

    def __init__(self, job: dict, secret: dict) -> None:
        url = _secure(job["url"])
        self.base = url if re.search(r"/csc/v\d+$", url) else f"{url}/csc/v1"
        self.head = {"Content-Type": "application/json", "Accept": "application/json"}
        info = self.call("info", {})
        ways, user, password = info.get("authType") or [], job["user"].strip(), secret.get("password", "")
        if "oauth2client" in ways:
            form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": user,
                                           "client_secret": password}).encode()
            where = _secure(info.get("oauth2") or self.base) + "/oauth2/token"
            said = self._send(where, form, {"Content-Type": "application/x-www-form-urlencoded"})
        elif "basic" in ways:
            word = base64.b64encode(f"{user}:{password}".encode()).decode()
            said = self._send(f"{self.base}/auth/login", b'{"rememberMe": false}',
                              {**self.head, "Authorization": f"Basic {word}"})
        else:
            raise Halt("Questo servizio fa entrare solo dal browser (OAuth 2 con codice): Pergamena non lo gestisce "
                       "ancora.")
        if not said.get("access_token"):
            raise Halt("Il servizio non ha accettato le credenziali. Non ho riprovato.")
        self.head["Authorization"] = f"Bearer {said['access_token']}"
        self.id = job.get("credential") or ""
        if not self.id:
            ask = {"userID": job["signer_id"]} if job.get("signer_id") else {}
            ids = self.call("credentials/list", ask).get("credentialIDs") or []
            if len(ids) != 1:
                raise Halt("Su questo account non c'è nessun certificato di firma." if not ids else
                           f"Su questo account ci sono più certificati: scrivi quale usare. ({', '.join(ids[:8])})")
            self.id = ids[0]
        self.about = self.call("credentials/info", {"credentialID": self.id, "certificates": "chain",
                                                    "certInfo": True, "authInfo": True})

    def _send(self, url: str, body: bytes, headers: dict) -> dict:
        try:
            data = post(url, body, headers)
            return json.loads(data) if data.strip() else {}
        except urllib.error.HTTPError as exc:
            try:
                said = json.loads(exc.read(100_000))
                text = str(said.get("error_description") or said.get("error") or "")[:200]
            except (ValueError, AttributeError, OSError):
                text = ""
            raise Halt(f"Il servizio di firma ha rifiutato la richiesta ({exc.code}){': ' + text if text else ''}. "
                       "Non ho riprovato.") from None
        except (OSError, ValueError) as exc:
            raise Halt(f"Il servizio di firma non risponde come previsto: {exc}") from None

    def call(self, name: str, body: dict) -> dict:
        answer = self._send(f"{self.base}/{name}", json.dumps(body).encode(), self.head)
        if not isinstance(answer, dict):
            raise Halt("Il servizio di firma ha dato una risposta che non capisco.")
        return answer


def send_code(job: dict, secret: dict) -> None:
    """Chiede al provider di mandare il codice usa e getta."""
    service = Service(job, secret)
    service.call("credentials/sendOTP", {"credentialID": service.id})


class Csc(signing.Local):
    """Firma con un servizio CSC. Le impronte partono tutte insieme, così basta un codice per il gruppo."""

    def __init__(self, job: dict, secret: dict) -> None:
        from asn1crypto import x509
        self.service = service = Service(job, secret)
        self.pin, self.otp = secret.get("pin", ""), secret.get("otp", "")
        about = service.about
        try:
            certs = [x509.Certificate.load(base64.b64decode(c)) for c in about["cert"]["certificates"]]
            self.algorithms = list(about["key"]["algo"])
            self.together = max(1, min(int(about.get("multisign") or 1), 50))
            self.ec = certs[0].public_key.algorithm == "ec"
        except (KeyError, IndexError, TypeError, ValueError):
            raise Halt("Il servizio di firma non ha dato i dati del certificato.") from None
        self.left, self.queue, self.tasks = 0, [], set()
        super().__init__(signing.key_signer(certs[0], certs[1:], self._sign))

    def expect(self, count: int) -> None:
        self.left = count

    def drop(self) -> None:
        self.left -= 1
        self._ready()

    async def _sign(self, data: bytes, digest: str) -> bytes:
        done = asyncio.get_running_loop().create_future()
        self.queue.append((hashlib.new(digest, data).digest(), digest, done))
        self._ready()
        return await done

    def _ready(self) -> None:
        if self.queue and len(self.queue) >= self.left:
            queue, self.queue = self.queue, []
            task = asyncio.get_running_loop().create_task(self._flush(queue))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def _flush(self, queue: list) -> None:
        try:
            made = await asyncio.to_thread(self._sign_all, [q[0] for q in queue], queue[0][1])
        except Exception as exc:
            for _, _, done in queue:
                if not done.done():
                    done.set_exception(exc if isinstance(exc, Halt) else Halt(f"Firma remota non riuscita: {exc}"))
            return
        for (_, _, done), value in zip(queue, made, strict=True):
            done.set_result(value)

    def _sign_all(self, hashes: list[bytes], digest: str) -> list[bytes]:
        texts = [base64.b64encode(h).decode() for h in hashes]
        ask = {"credentialID": self.service.id, "numSignatures": len(texts), "hash": texts}
        if self.pin:
            ask["PIN"] = self.pin
        if self.otp:
            ask["OTP"] = self.otp
        sad = self.service.call("credentials/authorize", ask).get("SAD")
        self.otp = ""
        if not sad:
            raise Halt("Il servizio non ha autorizzato la firma. Non ho riprovato.")
        plain, full = ("1.2.840.10045.2.1", "1.2.840.10045.4.3.2") if self.ec else \
            ("1.2.840.113549.1.1.1", "1.2.840.113549.1.1.11")
        algorithm = full if digest == "sha256" and full in self.algorithms else plain
        made = self.service.call("signatures/signHash", {
            "credentialID": self.service.id, "SAD": sad, "hash": texts, "hashAlgo": OIDS[digest],
            "signAlgo": algorithm}).get("signatures") or []
        if len(made) != len(texts):
            raise Halt("Il servizio ha restituito un numero di firme diverso da quello chiesto: non salvo niente.")
        return [base64.b64decode(m) for m in made]

    def close(self) -> None:
        self.pin = self.otp = ""
