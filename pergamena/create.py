"""PDF nuovi a partire da testo, Markdown e fatture elettroniche."""
from __future__ import annotations

import base64
import html
import io
import re
from pathlib import Path

import pymupdf

from .engine import PdfError
from .i18n import tr

CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.4; color: #1a2130; }
h1 { font-size: 20pt; margin: 0 0 8pt 0; } h2 { font-size: 14pt; margin: 12pt 0 4pt 0; }
h3 { font-size: 11.5pt; margin: 10pt 0 3pt 0; } p { margin: 0 0 6pt 0; }
th { text-align: left; background-color: #e9ecf2; padding: 4px; }
td { padding: 4px; border-bottom: 1px solid #9aa3b2; }
pre, code { font-family: monospace; font-size: 9pt; }
pre { background-color: #f1f3f7; padding: 6px; }
blockquote { margin: 4pt 0 6pt 0; padding-left: 10pt; border-left: 3px solid #9aa3b2; }
"""
TEXT = (".txt", ".md", ".markdown", ".log")


def from_html(body: str, title: str) -> bytes:
    """Impagina in A4 un HTML semplice, senza caricare nulla dall'esterno."""
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    story = pymupdf.Story(f"<body>{body}</body>", user_css=CSS)
    paper, places = pymupdf.paper_rect("a4"), []

    def note(place) -> None:
        if place.href and re.match(r"https?:|mailto:", place.href):
            place.page_num = number
            places.append(place)
    for number in range(1, 5000):       # noqa: B007 - lo legge note()
        device = writer.begin_page(paper)
        more, filled = story.place(paper + (51, 51, -51, -54))
        story.element_positions(note)
        story.draw(device)
        writer.end_page()
        if not more:
            break
        if pymupdf.Rect(filled).is_empty:
            raise PdfError(tr("Un elemento è più grande della pagina: non riesco a impaginarlo."))
    writer.close()
    doc = pymupdf.Story.add_pdf_links(pymupdf.open("pdf", buffer.getvalue()), places)
    doc.set_metadata({"title": title})
    doc.set_language("it")
    doc.subset_fonts()
    return doc.tobytes(garbage=3, deflate=True)


# ---------------------------------------------------------------- testo
def _read(path: str) -> str:
    data = Path(path).read_bytes()
    if len(data) > 20_000_000:
        raise PdfError(tr("Questo file di testo è troppo grande."))
    for code in ("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp1252"):
        try:
            return data.decode(code)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _inline(text: str) -> str:
    parts = re.split(r"(`[^`]+`)", text)
    for k, part in enumerate(parts):
        if k % 2:
            parts[k] = f"<code>{html.escape(part[1:-1])}</code>"
            continue
        t = html.escape(part)
        t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"[\1]", t)
        t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|mailto:[^)\s]+)\)", r'<a href="\2">\1</a>', t)
        t = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m[1] or m[2]}</b>", t)
        parts[k] = re.sub(r"(?<!\w)[*_](\S(?:.*?\S)?)[*_](?!\w)", r"<i>\1</i>", t)
    return "".join(parts)


def markdown(text: str) -> str:
    """Titoli, elenchi, tabelle, citazioni, codice, grassetto, corsivo e collegamenti."""
    out: list[str] = []
    para: list[str] = []
    lists: list[tuple[int, str]] = []       # rientro, tag

    def flush() -> None:
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()

    def close(indent: int = -1) -> None:
        while lists and lists[-1][0] > indent:
            out.append(f"</li></{lists.pop()[1]}>")
    lines = text.expandtabs(4).splitlines()
    k = 0
    while k < len(lines):
        line = lines[k]
        k += 1
        bare = line.strip()
        item = re.match(r"(\s*)([-*+]|\d+[.)])\s+(.*)", line)
        if bare.startswith(("```", "~~~")):
            flush()
            close()
            code = []
            while k < len(lines) and not lines[k].strip().startswith(bare[:3]):
                code.append(lines[k])
                k += 1
            k += 1
            out.append(f"<pre>{html.escape(chr(10).join(code))}</pre>")
        elif m := re.match(r"(#{1,6})\s+(.*?)\s*#*$", bare):
            flush()
            close()
            level = min(len(m[1]), 3)
            out.append(f"<h{level}>{_inline(m[2])}</h{level}>")
        elif re.fullmatch(r"([-*_])(\s*\1){2,}", bare):
            flush()
            close()
            out.append("<hr>")
        elif item:
            flush()
            indent, tag = len(item[1]), "ul" if item[2] in "-*+" else "ol"
            close(indent)
            if lists and lists[-1][0] == indent and lists[-1][1] != tag:
                close(indent - 1)
            if lists and lists[-1][0] == indent:
                out.append("</li>")
            else:
                out.append(f"<{tag}>")
                lists.append((indent, tag))
            out.append(f"<li>{_inline(item[3])}")
        elif "|" in bare and k < len(lines) and re.fullmatch(r"\|?(\s*:?-+:?\s*\|?)+", lines[k].strip()):
            flush()
            close()
            rows = [bare]
            k += 1
            while k < len(lines) and "|" in lines[k]:
                rows.append(lines[k].strip())
                k += 1
            out.append("<table>")
            for n, row in enumerate(rows):
                tag = "td" if n else "th"
                out.append("<tr>" + "".join(f"<{tag}>{_inline(c.strip())}</{tag}>"
                                            for c in row.strip("|").split("|")) + "</tr>")
            out.append("</table>")
        elif bare.startswith(">"):
            flush()
            close()
            out.append(f"<blockquote>{_inline(bare.lstrip('> '))}</blockquote>")
        elif not bare:
            flush()
            if k < len(lines) and not re.match(r"\s*([-*+]|\d+[.)])\s", lines[k]) and not lines[k].startswith("  "):
                close()
        elif lists and line.startswith(" "):
            out.append(" " + _inline(bare))
        else:
            close()
            para.append(bare)
    flush()
    close()
    return "\n".join(out)


def from_text(path: str) -> bytes:
    text = _read(path)
    if not text.strip():
        raise PdfError(tr("Questo file di testo è vuoto."))
    if path.lower().endswith((".md", ".markdown")):
        body = markdown(text)
    else:
        lines = (html.escape(ln.expandtabs(4)) for ln in text.replace("\x0c", "\n").splitlines())
        body = "".join(f"<p style='margin:0'>{re.sub('^ +', lambda m: '&#160;' * len(m[0]), ln) or '&#160;'}</p>"
                       for ln in lines)
    return from_html(body, Path(path).stem)


# ---------------------------------------------------------------- fattura elettronica
KINDS = {
    "TD01": tr("Fattura"), "TD02": tr("Acconto o anticipo su fattura"), "TD03": tr("Acconto o anticipo su parcella"),
    "TD04": tr("Nota di credito"), "TD05": tr("Nota di debito"), "TD06": tr("Parcella"),
    "TD07": tr("Fattura semplificata"),
    "TD08": tr("Nota di credito semplificata"), "TD09": tr("Nota di debito semplificata"),
    "TD16": tr("Integrazione fattura reverse charge interno"), "TD17": tr(
            "Integrazione o autofattura per servizi dall'estero"),
    "TD18": tr("Integrazione per acquisto di beni "
               "intracomunitari"), "TD19": tr("Integrazione o autofattura per acquisto di "
    "beni da soggetti non residenti"), "TD20": tr("Autofattura per regolarizzazione"),
    "TD21": tr("Autofattura per splafonamento"),
    "TD22": tr("Estrazione beni da deposito IVA"), "TD23": tr("Estrazione beni da deposito IVA con versamento "
                                                              "dell'IVA"),
    "TD24": tr("Fattura differita"), "TD25": tr("Fattura differita (triangolazione)"),
    "TD26": tr("Cessione di beni ammortizzabili e "
               "passaggi interni"), "TD27": tr("Fattura per autoconsumo o cessioni gratuite"),
    "TD28": tr("Acquisti da San Marino con IVA (fattura cartacea)"),
    "TD29": tr("Comunicazione per omessa o irregolare fatturazione")}
PAYMENTS = {
    "MP01": tr("Contanti"), "MP02": tr("Assegno"), "MP03": tr("Assegno circolare"),
    "MP04": tr("Contanti presso Tesoreria"),
    "MP05": tr("Bonifico"), "MP06": tr("Vaglia cambiario"), "MP07": tr("Bollettino bancario"),
    "MP08": tr("Carta di pagamento"),
    "MP09": "RID", "MP10": tr("RID utenze"), "MP11": tr("RID veloce"), "MP12": "RIBA", "MP13": "MAV",
    "MP14": tr("Quietanza erario"), "MP15": tr("Giroconto su conti di "
                                               "contabilità speciale"), "MP16": tr("Domiciliazione bancaria"),
    "MP17": tr("Domiciliazione postale"), "MP18": tr("Bollettino di conto corrente postale"),
    "MP19": "SEPA Direct Debit",
    "MP20": "SEPA Direct Debit CORE", "MP21": "SEPA Direct Debit B2B",
    "MP22": tr("Trattenuta su somme già riscosse"), "MP23": "PagoPA"}
NATURE = {
    "N1": tr("Escluse"), "N2": tr("Non soggette"), "N2.1": tr("Non soggette, territorialità"),
    "N2.2": tr("Non soggette, altri casi"),
    "N3": tr("Non imponibili"), "N3.1": tr("Non imponibili, esportazioni"), "N3.2": tr(
            "Non imponibili, cessioni intracomunitarie"),
    "N3.3": tr("Non imponibili, cessioni verso San Marino"), "N3.4": tr("Non imponibili, assimilate alle esportazioni"),
    "N3.5": tr("Non imponibili, dichiarazione d'intento"), "N3.6": tr("Non imponibili, altre operazioni"),
    "N4": tr("Esenti"),
    "N5": tr("Regime del margine, IVA non esposta"), "N6": tr("Inversione contabile"),
    "N7": tr("IVA assolta in altro stato UE")}
REGIMES = {"RF01": tr("Ordinario"), "RF02": tr("Contribuenti minimi"), "RF18": tr("Altro"), "RF19": tr("Forfettario"),
           "RF20": tr("Transfrontaliero di franchigia IVA"), "RF21": tr(
                   "Forfettario per volontariato e promozione sociale")}


def _root(data: bytes):
    from lxml import etree
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, recover=True, huge_tree=False)
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError):
        return None
    return root if root is not None and etree.QName(root).localname.startswith("FatturaElettronica") else None


def is_invoice(data: bytes) -> bool:
    return b"FatturaElettronica" in data[:4000] and _root(data) is not None


def _all(node, path: str) -> list:
    """Figli per nome locale: i prefissi cambiano da un gestionale all'altro."""
    found = [node]
    for name in path.split("/"):
        found = [c for n in found for c in n if isinstance(c.tag, str) and c.tag.rsplit("}", 1)[-1] == name]
    return found


def _get(node, path: str) -> str:
    found = _all(node, path)
    return " ".join((found[0].text or "").split()) if found else ""


def _money(text: str) -> str:
    try:
        value = f"{float(text):,.2f}"
    except ValueError:
        return text
    return value.translate(str.maketrans(",.", ".,"))


def _quantity(text: str) -> str:
    try:
        value = f"{float(text):,.8f}".rstrip("0")
    except ValueError:
        return text
    whole, _, rest = value.partition(".")
    return whole.replace(",", ".") + "," + rest.ljust(2, "0")


def _date(text: str) -> str:
    return "/".join(reversed(text[:10].split("-"))) if re.match(r"\d{4}-\d\d-\d\d", text) else text


def _party(node, title: str) -> str:
    base = "DatiAnagrafici/" if _all(node, "DatiAnagrafici") else ""
    ids = "DatiAnagrafici/" if base else "IdentificativiFiscali/"
    other = "AltriDatiIdentificativi/" if _all(node, "AltriDatiIdentificativi") else ""     # fattura semplificata
    names = base + "Anagrafica/" if base else other
    name = _get(node, names + "Denominazione") or " ".join(
        v for v in (_get(node, names + "Nome"), _get(node, names + "Cognome")) if v)
    seat = next(iter(_all(node, "Sede") or _all(node, "AltriDatiIdentificativi/Sede")), None)
    rows = [f"<b>{html.escape(name)}</b>"]
    if seat is not None:
        rows.append(html.escape(" ".join(v for v in (_get(seat, "Indirizzo"), _get(seat, "NumeroCivico")) if v)))
        city = " ".join(v for v in (_get(seat, "CAP"), _get(seat, "Comune")) if v)
        area = ", ".join(v for v in (_get(seat, "Provincia"), _get(seat, "Nazione")) if v)
        rows.append(html.escape(city + (f" ({area})" if area else "")))
    vat = _get(node, ids + "IdFiscaleIVA/IdPaese") + _get(node, ids + "IdFiscaleIVA/IdCodice")
    regime = _get(node, base + "RegimeFiscale") or _get(node, "RegimeFiscale")
    for text, value in ((tr("Partita IVA"), vat), (tr("Codice fiscale"), _get(node, ids + "CodiceFiscale")),
                        (tr("Regime"), REGIMES.get(regime, regime)), (tr("Email"), _get(node, "Contatti/Email")),
                        (tr("Telefono"), _get(node, "Contatti/Telefono"))):
        if value:
            rows.append(f"{text}: {html.escape(value)}")
    return f"<td style='width:50%;border:none'><p style='color:#4a5568'>{title}</p><p>{'<br>'.join(rows)}</p></td>"


def _table(heads: tuple, rows: list[list[str]], right: tuple = ()) -> str:
    def cell(tag: str, k: int, text: str) -> str:
        style = " style='text-align:right'" if k in right else ""
        return f"<{tag}{style}>{html.escape(text)}</{tag}>"
    used = [k for k in range(len(heads)) if any(r[k] for r in rows)]
    body = "".join("<tr>" + "".join(cell("td", k, r[k]) for k in used) + "</tr>" for r in rows)
    return "<table style='width:100%'><tr>" + "".join(cell("th", k, heads[k]) for k in used) + f"</tr>{body}</table>"


def _body(head, body) -> str:
    general = next(iter(_all(body, "DatiGenerali/DatiGeneraliDocumento")), None)
    if general is None:
        raise PdfError(tr("Questa fattura elettronica è incompleta: mancano i dati generali."))
    kind, money = _get(general, "TipoDocumento"), _get(general, "Divisa") or "EUR"
    out = [f"<h1>{html.escape(KINDS.get(kind, tr('Documento ') + kind))} {html.escape(_get(general, 'Numero'))}</h1>",
           tr("<p>Data: <b>{0}</b>, tipo "
              "{1}, valuta {2}</p>").format(_date(_get(general, "Data")), html.escape(kind), html.escape(money)),
           "<table style='width:100%'><tr>", _party(_all(head, "CedentePrestatore")[0], tr("Chi emette")),
           _party(_all(head, "CessionarioCommittente")[0], tr("A chi")), "</tr></table>"]
    code = _get(head, "DatiTrasmissione/CodiceDestinatario")
    mail = _get(head, "DatiTrasmissione/PECDestinatario")
    if code or mail:
        out.append(f"<p>Recapito: {html.escape(', '.join(v for v in (code, mail) if v))}</p>")
    reason = " ".join(" ".join((n.text or "").split()) for n in _all(general, "Causale"))
    if reason:
        out.append(f"<p>Causale: {html.escape(reason)}</p>")
    refs = []
    for tag, name in (("DatiOrdineAcquisto", tr("Ordine")), ("DatiContratto", tr("Contratto")),
                      ("DatiConvenzione", tr("Convenzione")), ("DatiRicezione", tr("Ricezione")),
                      ("DatiFattureCollegate", tr("Fattura collegata")), ("DatiDDT", "DDT")):
        for n in _all(body, f"DatiGenerali/{tag}"):
            number = _get(n, "IdDocumento") or _get(n, "NumeroDDT")
            refs.append([name, number, _date(_get(n, "Data") or _get(n, "DataDDT")), _get(n, "CodiceCIG"),
                         _get(n, "CodiceCUP")])
    if refs:
        out.append(tr("<h2>Riferimenti</h2>") + _table((tr("Tipo"), tr("Numero"), tr("Data"), "CIG", "CUP"), refs))
    rows = []
    for n in _all(body, "DatiBeniServizi/DettaglioLinee"):
        text = _get(n, "Descrizione")
        start, end = _date(_get(n, "DataInizioPeriodo")), _date(_get(n, "DataFinePeriodo"))
        if start or end:
            text += tr(" (periodo {0} - {1})").format(start or '…', end or '…')
        off = [("-" if _get(d, "Tipo") == "SC" else "+")
               + (f"{_quantity(_get(d, 'Percentuale'))}%" if _get(d, "Percentuale") else _money(_get(d, "Importo")))
               for d in _all(n, "ScontoMaggiorazione")]
        rows.append([_get(n, "NumeroLinea"), text, _quantity(_get(n, "Quantita")) if _get(n, "Quantita") else "",
                     _get(n, "UnitaMisura"), _quantity(_get(n, "PrezzoUnitario")), " ".join(off),
                     _rate(n), _money(_get(n, "PrezzoTotale"))])
    for n in _all(body, "DatiBeniServizi"):         # fattura semplificata
        if _get(n, "Importo"):
            rows.append(["", _get(n, "Descrizione"), "", "", "", "",
                         _rate(n) or f"IVA {_money(_get(n, 'DatiIVA/Imposta'))}", _money(_get(n, "Importo"))])
    out.append(tr("<h2>Beni e servizi</h2>") + _table(
        ("N.", tr("Descrizione"), tr("Quantità"), tr("Unità"), tr("Prezzo"), tr("Sconto"), "IVA", tr("Totale")), rows,
        (2, 4, 7)))
    funds = [[tr("Cassa previdenziale {0}").format(_get(n, 'TipoCassa')), f"{_quantity(_get(n, 'AlCassa'))}%",
              _money(_get(n, "ImportoContributoCassa"))] for n in _all(general, "DatiCassaPrevidenziale")]
    funds += [[tr("Ritenuta {0}, causale {1}").format(_get(n, 'TipoRitenuta'), _get(n, 'CausalePagamento')),
               f"{_quantity(_get(n, 'AliquotaRitenuta'))}%", _money(_get(n, "ImportoRitenuta"))]
              for n in _all(general, "DatiRitenuta")]
    if _get(general, "DatiBollo/BolloVirtuale"):
        funds.append([tr("Imposta di bollo assolta in modo "
                         "virtuale"), '', _money(_get(general, "DatiBollo/ImportoBollo"))])
    if funds:
        out.append(tr("<h2>Cassa, ritenute, bollo</h2>") + _table((tr("Voce"), tr("Aliquota"), tr("Importo")), funds,
                                                                  (1, 2)))
    totals = [[_rate(n), _money(_get(n, "ImponibileImporto")), _money(_get(n, "Imposta")),
               {"I": tr("Immediata"), "D": tr("Differita"),
                "S": tr("Scissione dei pagamenti")}.get(_get(n, "EsigibilitaIVA"), ''),
               _get(n, "RiferimentoNormativo")] for n in _all(body, "DatiBeniServizi/DatiRiepilogo")]
    if totals:
        out.append(tr("<h2>Riepilogo IVA</h2>") + _table(
            (tr("Aliquota"), tr("Imponibile"), tr("Imposta"), tr("Esigibilità"), tr("Riferimento")), totals, (1, 2)))
    total = _get(general, "ImportoTotaleDocumento")
    if total:
        out.append(tr("<h2 style='text-align:right'>Totale documento: {0} "
                      "{1}</h2>").format(_money(total), html.escape(money)))
    pays = [[PAYMENTS.get(_get(n, "ModalitaPagamento"), _get(n, "ModalitaPagamento")),
             _date(_get(n, "DataScadenzaPagamento")), _get(n, "IBAN"), _get(n, "IstitutoFinanziario"),
             _money(_get(n, "ImportoPagamento"))] for n in _all(body, "DatiPagamento/DettaglioPagamento")]
    if pays:
        out.append(tr("<h2>Pagamento</h2>") + _table((tr("Modo"), tr("Scadenza"), "IBAN", tr("Banca"), tr("Importo")),
                                                 pays, (4,)))
    names = [_get(n, "NomeAttachment") for n in _all(body, "Allegati")]
    if names:
        out.append(tr("<p>Allegati, nel pannello Allegati: {0}</p>").format(html.escape(', '.join(names))))
    return "".join(out)


def _rate(node) -> str:
    rate, nature = _get(node, "AliquotaIVA") or _get(node, "DatiIVA/Aliquota"), _get(node, "Natura")
    if nature:
        return f"{nature} {NATURE.get(nature) or NATURE.get(nature.split('.')[0], '')}".strip()
    return f"{_quantity(rate).removesuffix(',00')}%" if rate else ""


def from_invoice(data: bytes, name: str) -> bytes:
    """Una fattura elettronica italiana in forma leggibile. L'XML e gli allegati restano dentro il PDF."""
    root = _root(data)
    if root is None:
        raise PdfError(tr("Questo file XML non è una fattura elettronica."))
    head = next(iter(_all(root, "FatturaElettronicaHeader")), None)
    bodies = _all(root, "FatturaElettronicaBody")
    if head is None or not bodies or not _all(head, "CedentePrestatore") or not _all(head, "CessionarioCommittente"):
        raise PdfError(tr("Questa fattura elettronica è incompleta: mancano i dati di chi emette o riceve."))
    note = (tr("<p style='font-size:8.5pt;color:#4a5568'>Copia leggibile creata da Pergamena. Fa fede il file XML "
            "trasmesso al Sistema di Interscambio, che trovi fra gli allegati.</p>"))
    doc = pymupdf.open()
    for body in bodies:         # un lotto contiene più fatture
        doc.insert_pdf(pymupdf.open("pdf", from_html(_body(head, body) + note, name)))
    doc.set_metadata({"title": name})
    doc.set_language("it")
    doc.embfile_add(name, data, filename=name, ufilename=name)
    for body in bodies:
        for n in _all(body, "Allegati"):
            try:
                content = base64.b64decode("".join((_all(n, "Attachment")[0].text or "").split()))
            except (IndexError, ValueError):
                continue
            title, k = _get(n, "NomeAttachment") or "allegato", 2
            base = title = title.replace("/", "_").replace("\\", "_")
            while title in doc.embfile_names():
                title = f"{k} {base}"
                k += 1
            doc.embfile_add(title, content, filename=title, ufilename=title)
    return doc.tobytes(garbage=3, deflate=True)
