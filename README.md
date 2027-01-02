<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/banner-dark.svg">
  <img src="docs/art/banner-light.svg" width="900" alt="Pergamena, a PDF reader and editor for Linux, macOS, Windows and Android. Pergamena, un lettore ed editor PDF.">
</picture>
</h1>

<div align="center">

A PDF reader and editor for Linux, macOS and Windows. No ads, no account.<br>
Un lettore ed editor PDF per Linux, macOS e Windows. Senza pubblicità, senza account.

**[English](#english)** · **[Italiano](#italiano)**

![Linux, macOS, Windows, Android](https://img.shields.io/badge/Linux%20·%20macOS%20·%20Windows%20·%20Android-64--bit-b4391f)
![Six languages](https://img.shields.io/badge/languages-it%20·%20en%20·%20fr%20·%20de%20·%20es%20·%20pt-1c5fd1)
![No ads, no account](https://img.shields.io/badge/ads%20%26%20accounts-none-1d7040)
![License AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-6b4fa0)

</div>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/divider-dark.svg">
  <img src="docs/art/divider-light.svg" width="900" alt="">
</picture>
</p>

<a name="english"></a>

## English

Pergamena opens, annotates, edits, converts, signs and protects PDF files on Linux, macOS and Windows, with a
companion app for Android. Documents are processed on your computer; the few cases in which the network is used
are listed under [Network](#network). It is a young project by a single author: read
[Known limits](#known-limits) and [How far it has been tested](#how-far-it-has-been-tested) before relying on it.

<p align="center"><a href="#whats-new">What's new</a> · <a href="#main-features">Features</a> · <a href="#a-closer-look">A closer look</a> · <a href="#install">Install</a> · <a href="#what-it-does-in-detail">Details</a> · <a href="#known-limits">Known limits</a> · <a href="#how-far-it-has-been-tested">Tested on</a></p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/en/home-dark.png">
  <img src="docs/en/home.png" width="860" alt="Pergamena's start screen: a search box for tools, five large buttons (open a document, convert to Word, read a scan, merge files, sign) and the recent documents">
</picture>
</p>

<a name="whats-new"></a>

### <img src="docs/art/new.svg" width="28" height="28" alt=""> What's new

| Version | What changed |
|---|---|
| **0.15.0** | When you change a text, letters that the document's font lacks are written with the same family installed on the computer (same weight, italic and width), or with the closest match; the editor says which letters change font while you type. New letters no longer come out empty with some OpenType fonts. |
| **0.14.1** | In a narrow *Signatures* panel the texts are no longer cut off on the right. |
| **0.14.0** | *Signatures* panel: from each signature in a PDF you can go to its spot on the page, open the document as it was when it was applied, and view and save the certificate. |
| **0.13.0** | **Objects** tool in *Edit*: lines, boxes, vector drawings and images already on the page can be selected, moved, resized, recoloured and deleted, with undo. [What it cannot do](#known-limits) is listed too. |
| **0.12.4** | The before/after comparison in *Reduce file size* zooms from 10% to 3200% with both halves on the same spot, and its window can be enlarged to full screen. |

The published version is 0.15.0: see the [Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest).

<a name="main-features"></a>

### <img src="docs/art/features.svg" width="28" height="28" alt=""> Main features

<table>
<tr>
<td width="50%" valign="top"><img src="docs/art/read.svg" width="40" height="40" alt=""><br><b>Reading</b><br>Tabs, thumbnails, search that tolerates typos (also across a folder), two views of the same document, reading ruler, read-aloud.</td>
<td width="50%" valign="top"><img src="docs/art/annotate.svg" width="40" height="40" alt=""><br><b>Annotating and filling in</b><br>Highlights, notes, stamps, pen, shapes, measurements to scale, form filling, handwritten signature and initials.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/edit.svg" width="40" height="40" alt=""><br><b>Editing</b><br>Rewrites paragraphs of horizontal text, find and replace, moves and swaps images, creates and fixes links. The Objects tool moves, resizes, recolours and deletes lines, boxes and vector drawings already on the page.</td>
<td width="50%" valign="top"><img src="docs/art/convert.svg" width="40" height="40" alt=""><br><b>Converting</b><br>PDF to Word, LibreOffice, Excel, PowerPoint, EPUB, HTML, Markdown, images, and back, with flowing or fixed layout.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/compress.svg" width="40" height="40" alt=""><br><b>Reducing file size</b><br>Presets you can change, settings file by file, the resulting size shown before saving, a before/after comparison with zoom.</td>
<td width="50%" valign="top"><img src="docs/art/sign.svg" width="40" height="40" alt=""><br><b>Signing and verifying</b><br>Digital signature with a certificate file (PAdES and CAdES), verification with Trusted List, revocation and eIDAS checks, the signer's certificate to view and save.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/batch.svg" width="40" height="40" alt=""><br><b>Many files at once</b><br>Convert, OCR, compress, watermark, number, split, merge, verify, sign and print whole folders.</td>
<td width="50%" valign="top"><img src="docs/art/access.svg" width="40" height="40" alt=""><br><b>Accessibility</b><br>Four themes with WCAG AA contrast checked by the tests, interface up to 200%, keyboard use, names for screen readers.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/ocr.svg" width="40" height="40" alt=""><br><b>Text recognition (OCR)</b><br>Tesseract built in, with Italian and English and other languages on request. The page is straightened and cleaned first.</td>
<td width="50%" valign="top"><img src="docs/art/shield.svg" width="40" height="40" alt=""><br><b>Protecting</b><br>Redaction that removes the content, removal of hidden data, AES-256 passwords.</td>
</tr>
</table>

<a name="a-closer-look"></a>

### <img src="docs/art/look.svg" width="28" height="28" alt=""> A closer look

#### <img src="docs/art/objects.svg" width="24" height="24" alt=""> Editing what is already on the page

The Objects tool selects lines, boxes, vector drawings and images that are part of the PDF. One click takes one, Shift adds, a dragged box takes several, a double click takes a whole drawing such as a logo. Then drag, resize from the corner, delete, or change colour and line width. The rest of the page is not rewritten, and every step can be undone.

<p align="center"><img src="docs/en/objects.png" width="860" alt="An invoice open in Edit mode with the Objects tool: the logo, made of several strokes, is selected as one drawing with a resize handle in its corner"></p>

#### <img src="docs/art/convert.svg" width="24" height="24" alt=""> Converting

PDF to Word, LibreOffice, Excel, PowerPoint, EPUB, HTML and Markdown. For text documents you choose whether the text flows or every box stays where it was; pages of another size can be fitted to A4.

<p align="center"><img src="docs/en/convert.png" width="560" alt="The conversion window: format, layout, page range from 1 to 12 and the option to fit the pages to A4"></p>

#### <img src="docs/art/compress.svg" width="24" height="24" alt=""> Reducing file size

Presets you can edit, settings file by file, and the resulting size computed before saving. Text and drawings are never turned into images.

<p align="center"><img src="docs/en/compress.png" width="760" alt="The Reduce file size window: three files with their size now and after, the E-mail preset and the maximum size option"></p>

Before saving you can compare each page before and after, zoomed up to 3200%, with both halves on the same spot.

<p align="center"><img src="docs/en/zoom.png" width="760" alt="The before and after comparison at 300%: the same detail of a photo of a coffee cup on both sides, 723 KB before and 32 KB after"></p>

#### <img src="docs/art/batch.svg" width="24" height="24" alt=""> Many files at once

One operation on a whole folder: convert, OCR, compress, watermark, number, split, merge, verify, sign or print. The originals are not overwritten.

<p align="center"><img src="docs/en/batch.png" width="680" alt="The Work on many files window: the operation Convert to Word, where to put the results and a list of five PDFs"></p>

#### <img src="docs/art/compare.svg" width="24" height="24" alt=""> Comparing two versions

Two versions side by side, with the differences in text and graphics marked and listed.

<p align="center"><img src="docs/en/compare.png" width="860" alt="Two versions of a report side by side, with the changed words marked in colour and the page thumbnails on the left"></p>

#### <img src="docs/art/annotate.svg" width="24" height="24" alt=""> Annotating

Highlights, notes, stamps, pen, shapes and measurements to scale. Shown here with the dark theme.

<p align="center"><img src="docs/en/dark.png" width="860" alt="A report open in the dark theme with the annotation tools: highlighter, note, stamp, pen and shapes"></p>

#### <img src="docs/art/sign.svg" width="24" height="24" alt=""> Signatures in a signed PDF

The *Signatures* panel lists who signed and the outcome of each check. From a signature you can go to its spot on the page, open the document as it was when it was signed, and view or save the certificate. The example uses test certificates, so the outcome is "not valid".

<p align="center"><img src="docs/en/signatures.png" width="860" alt="A signed record with the Signatures panel on the left: two signers, the outcome of the checks, the Actions button, and the first signature framed on the page"></p>

<a name="install"></a>

### <img src="docs/art/install.svg" width="28" height="28" alt=""> Install

Pick your system. Each one has a single command that downloads and installs Pergamena, and a manual way for those
who prefer to download the file themselves from the [Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest). Everything is 64-bit, and the
files are not signed: read the note under each system.

| System | One command | Or download |
|---|---|---|
| [Linux](#linux) | `curl … install.sh \| bash` | `.deb`, `.rpm` or `.pkg.tar.zst` |
| [Windows](#windows) | `irm … install.ps1 \| iex` | setup `.exe`, portable `.zip`, or `.msi` for many PCs |
| [macOS](#macos) | `curl … install.sh \| bash` | `.zip` with the app (blocked by Gatekeeper) |

<a name="linux"></a>

#### <img src="docs/art/linux.svg" width="24" height="24" alt=""> Linux

Paste this line in a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

The script recognises the distribution family (Debian, Ubuntu and Mint; Fedora; Arch, CachyOS, Manjaro and EndeavourOS) and
the processor (x86_64 or aarch64), downloads the right package of the latest version, checks its SHA-256 and
installs it with your package manager, which asks for your password. Pergamena then appears in the applications menu.

- **Needs**: `curl`, and a 64-bit system with glibc 2.39 or later, that is Debian 13, Ubuntu 24.04, Mint 22,
  Fedora 43, Arch, or later versions.
- **Update**: run the same line again.
- **Remove**: the same line with `--uninstall` at the end:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash -s -- --uninstall
  ```

<details>
<summary><b>By hand: download the package and install it</b></summary>

Download from the [Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) the one file for your distribution, then run the one command
that goes with it, in the folder where the file is. Files with `amd64` or `x86_64` in the name are for Intel and AMD
processors, those with `arm64` or `aarch64` for ARM.

Debian, Ubuntu, Mint (file ending in `.deb`):

```bash
sudo apt install ./pergamena_*.deb
```

Fedora (file ending in `.rpm`):

```bash
sudo dnf install ./pergamena-*.rpm
```

Arch, Manjaro, EndeavourOS (file ending in `.pkg.tar.zst`):

```bash
sudo pacman -U ./pergamena-*.pkg.tar.zst
```

The Fedora package is not signed, so `dnf` may ask for confirmation.

</details>

<a name="windows"></a>

#### <img src="docs/art/windows.svg" width="24" height="24" alt=""> Windows 11 and 10 (64-bit)

**With the setup.** Download `Pergamena-…-windows-x64-setup.exe` from the
[Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) and open it.
It installs for the whole computer, in Program Files, or only for you, without administrator rights. To update, open the
setup of the new version. To remove it: Settings > Apps. Details and silent options are in the
[setup guide](docs/en/windows-setup.md).

**With one command.** Open PowerShell and paste this line. No administrator rights are needed.

```powershell
irm https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.ps1 | iex
```

The script downloads [uv](https://docs.astral.sh/uv/), a private copy of Python and the libraries (about 250 MB)
into your user folder, then checks that everything works. Pergamena appears in the Start menu and under
"Open with". To update, run the line again. To remove it: Settings > Apps.

**Without installing.** Download `Pergamena-…-windows-x64.zip`, unzip it anywhere and open `pergamena.exe` inside the
folder. To remove it you delete the folder.

**On many PCs.** `Pergamena-…-windows-x64.msi` is for Group Policy, scripts and similar tools: the
[MSI guide](docs/en/windows-msi.md) explains its parameters.

None of these files is signed, so the first time Windows SmartScreen shows a warning: choose "More info", then "Run
anyway".

<a name="macos"></a>

#### <img src="docs/art/mac.svg" width="24" height="24" alt=""> macOS 14 or later (Apple silicon)

Open Terminal and paste this line:

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

The script builds `Pergamena.app` on your Mac and puts it in Applications; it takes a few minutes and needs Apple's
command line tools (it tells you how to get them if they are missing). To update, run the line again. To remove it,
drag the app to the Bin.

This is the recommended way because the app is not signed with an Apple certificate: one built on your Mac runs,
while the ready-made `Pergamena-…-macos-arm64.zip` on the [Releases page](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) is stopped by Gatekeeper
when downloaded with a browser. There is no version for Intel Macs.

#### <img src="docs/art/android.svg" width="24" height="24" alt=""> Android (phones and tablets, Android 8 and later)

See [android/](android/README.md). Same six languages, same
look, reading, annotation, editing, scanning with OCR, signing and verification. It has only ever been tried on a
simulated Android, never on a real device.

<a name="iphone-and-ipad"></a>

#### iPhone and iPad: not planned

There is no version for iOS or iPadOS, and none is planned. The reasons:

- **Getting it onto a device.** Outside the App Store, an app installed with a free Apple account
  [stops opening after 7 days and only 3 such apps fit on a device](https://faq.altstore.io/altstore-world/your-altstore).
  Offering it from a website is allowed in the EU only to organisations that meet
  [Apple's criteria](https://developer.apple.com/support/web-distribution-eu), such as a stock exchange listing, a
  one-million-dollar letter of credit or an app with over a million installs a year: a one-person project meets
  none of them.
- **The licence.** Pergamena is AGPL because the PDF library it is built on (MuPDF) is. In 2010 the Free Software
  Foundation held that the App Store terms are incompatible with the GPL, and a
  [GPL program was removed from the store](https://lwn.net/Articles/391423). Whether this still holds for an AGPL
  app today has not been checked with a lawyer, so the store is not a path to rely on.
- **The work.** The Android code cannot be reused: it would be a new app written almost from scratch, with no
  Apple device to try it on.

<details>
<summary><b>Processors and optional programs</b></summary>

Everything is 64-bit; there are no 32-bit builds.

| System | Intel and AMD (x86_64) | 64-bit ARM |
|---|---|---|
| Linux | deb, rpm and Arch packages | deb, rpm and Arch packages (aarch64) |
| Windows | setup, MSI, `install.ps1`, or the portable zip | the same x64 build, emulated by Windows 11 on ARM |
| macOS | not available: the libraries used are no longer published for Intel Macs | Apple silicon (M1 and later) |

Some features use programs already on your system; when one is missing, Pergamena tells you how to get it.

| For | Windows | macOS (with [Homebrew](https://brew.sh)) |
|---|---|---|
| Word, Excel, PowerPoint: LibreOffice | `winget install -e --id TheDocumentFoundation.LibreOffice` | `brew install --cask libreoffice` |
| PDF/A: Ghostscript | `winget install -e --id ArtifexSoftware.GhostScript` | `brew install ghostscript` |

Text recognition (Tesseract) is inside Pergamena with Italian and English; other languages are downloaded from the
OCR window. On Arch, voice and PDF/A come with `sudo pacman -S speech-dispatcher espeak-ng ghostscript`.

</details>

<details>
<summary><b>Building the Linux packages from source</b></summary>

Only needed if you want to make the packages yourself. It requires Docker, `dpkg-deb` and `rpmbuild` (on Debian and
Ubuntu: `sudo apt install docker.io dpkg-dev rpm`), and builds for the processor of the machine it runs on.

```bash
git clone https://github.com/KonjikiNoYami1991/pergamena
cd pergamena
packaging/build-all.sh
```

The three packages (`.deb`, `.rpm`, `.pkg.tar.zst`) end up in `dist/`; install the one for your distribution as
described under "By hand" above.

</details>

<a name="language-theme-and-text-size"></a>

### <img src="docs/art/language.svg" width="28" height="28" alt=""> Language, theme and text size

- **Language**: Italian, English, French, German, Spanish and Portuguese (Brazilian). Pergamena follows the language
  of your computer and falls back to English when yours is not among them. You can pick another one in
  *Settings > Language*; it applies the next time you open the program.
- **Light, dark and high contrast** follow the system, and switch live when the system does.
- **Text size** follows the one set on your computer (read at startup), or choose a fixed size from 90% to 200%.
- **Page ranges**: wherever a tool asks which pages, doing nothing means *all pages*. Two number
  boxes, *from* and *to*, start on the first and last page; a list such as `1-3, 5, 8-` is there for scattered pages.

French, German, Spanish and Portuguese were translated by the author of the code and have not been reviewed by
native speakers yet: corrections are welcome.

<a name="what-it-does-in-detail"></a>

### <img src="docs/art/details.svg" width="28" height="28" alt=""> What it does, in detail

<details>
<summary><b>Show the full list</b></summary>

- **Read**: tabs, thumbnails, search that forgives typos and can cover a whole folder, one or two pages, two views
  of the same document, back and forward between visited places, automatic scrolling, printing.
- **Bookmarks**: rename, reorder, nest, or create them automatically from headings.
- **Annotate**: highlight text or areas, notes, callouts, stamps, pen, shapes, revision clouds, measurements to scale.
  Comments have replies, status, filters and a summary in HTML, CSV or text.
- **Fill in and sign**: fields with Tab and Space; ticks, crosses and dates where there are no fields; handwritten
  signature and initials. Create fields too, finding lines and boxes automatically, including fields that calculate
  themselves (sum, product, average, minimum, maximum) and keep working in Acrobat.
- **Digital signature** with a certificate in a .p12 or .pfx file: signed PDF (PAdES) or .p7m envelope (CAdES),
  timestamp and long-term validity. Also on many files: one password request, an outcome for each file, only the
  failed ones are retried. Every signature is checked before it is saved.
- **Edit**: rewrites paragraphs with style, colour, alignment and lists; find and replace; move, resize, align and
  swap images; select the graphic objects already on the page (one, several with Shift or a dragged box, a whole
  drawing with a double click) to move, resize, recolour or delete them, with undo; create and fix links. Changed
  text keeps the document's font; for letters that font lacks, the same family on your computer is used.
- **Pages**: reorder, rotate, delete, duplicate, insert, extract, merge, crop, watermark, numbers, headers,
  letterhead, several pages per sheet, booklet, poster. Split by pages, ranges, bookmarks, blank pages or size.
- **Convert**: PDF to Word, ODT, RTF, Excel, PowerPoint, EPUB, HTML, Markdown, text and images, keeping the style;
  Word, Excel, PowerPoint, images, text, Markdown and web pages to PDF; OCR, deskewing, greyscale, PDF/A-2b. For
  Word and LibreOffice choose the layout: *flowing* (easy to rewrite), *faithful* (every box in its place, for
  manuals and flyers) or *automatic*. PowerPoint slides keep heavily designed pages as they are. Pages of another
  size, such as Letter, can be fitted to A4.
- **OCR** prepares the page first: it straightens it, turns it the right way up, removes shadows, coloured
  paper and fax specks. On our own bench of 43 pages with known text (39 of them built and damaged on purpose, so
  not a substitute for your scans), wrong characters dropped from 14.9% to 0.9%. Curved photos of an open book
  remain weak (3 to 9% errors).
- **Reduce file size**: one window for one or many PDFs, presets you can edit and add, the parameters in view,
  settings file by file, a maximum size target, and a before/after comparison. Photos use jpegli and MozJPEG;
  drawings and black-and-white stay lossless; text never becomes an image. An optional **watched folder** lightens
  every PDF dropped into it.
- **Web page to PDF** using the Chrome-family browser you already have, with real text and links.
- **E-invoices**: opens Italian FatturaPA XML and `.p7m` files in readable form, with attachments.
- **Protect**: redaction that removes the content, removal of hidden data, AES-256 passwords.
- **Verify signatures** in PDF, `.p7m`, `.p7s` and XML with the
  [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader) engine: integrity, chain of trust, AgID Trusted List,
  revocation, timestamps, eIDAS requirements, a report to save. For the signatures inside a PDF, the panel also
  goes to the spot where a signature is drawn, opens the document as it was when that signature was applied, and
  shows the signer's certificate, which can be saved as .cer or .pem.
- **Compare** two versions side by side, with the list of differences in text and graphics.

`Ctrl+K` finds any command by name. `F1` lists the shortcuts.

</details>

<a name="accessibility"></a>

### <img src="docs/art/access.svg" width="28" height="28" alt=""> Accessibility

Four themes whose WCAG AA contrast is verified by the tests, an interface that scales to 200%, page colours of your
choice, a reading ruler, the **Easy reading** panel (F7) with resizable text, read-aloud (F8), and control names
exposed to screen readers in every language. Anything that is dragged can also be done with two taps, and the
drawing tools work from the keyboard. Automated tests open every window in each language and fail if a label is
cut off or a control has no name.

<a name="known-limits"></a>

### <img src="docs/art/limits.svg" width="28" height="28" alt=""> Known limits

<details>
<summary><b>Show the known limits</b></summary>

- Changing a text keeps the document's font only for letters the document already contains: PDFs usually embed
  just the letters they use. For new letters Pergamena looks for the same family on your computer, then for a font
  with the same measurements (Liberation for Arial and Times, Carlito for Calibri), then for the most similar one,
  and tells you which case applies while you type. If the family is not installed the new words look different:
  install that font, or expect a visible change. Words are never written half in one font and half in another, so
  a word with one missing letter changes font as a whole. Type 3 fonts are never reused.
- Dates are written day/month/year in every language, and amounts in e-invoices keep the Italian format.
- The language changes at the next start, not live. The text size is read from the system at startup.
- Text editing works on horizontal text; table borders and images do not move with the text.
- The Objects tool moves, resizes and deletes lines, boxes, vector drawings and images already on the page, and
  changes the colour and line width of paths. What it does not do: it does not rotate objects; it does not change
  the shape of a path point by point; text is handled only by the text tool, so a logo made of live text is not
  picked up; colour gradients (shadings) cannot be selected; an object under a clipping mask cannot be dragged
  outside the mask (the tool says so, and the whole clipped drawing can be moved instead); a drawing stored as a
  single block (form) moves only as a whole, unless it covers most of the page; when an object is resized its line
  width scales with it; the new colour is always RGB, also in CMYK documents; where objects overlap a click takes the
  smallest one, and Tab steps through all of them; pages with more than 20,000 objects are refused. Which strokes belong to the same
  drawing is a guess based on how the file is written and on what touches what: check the selection before moving.
- Digital signature only with a certificate file. Smart cards, tokens and providers' remote signing are not
  supported: use the provider's program, then verify the result here. The handwritten signature is only a drawing.
- Signature verification is technical: Pergamena is not a qualified validation service (art. 33 eIDAS).
- Signatures panel: a signature without a visible appearance has no spot to go to, and the panel says so. The
  document "as it was" at a signature is a copy to look at: its own signatures are not checked in that tab, and it
  is not offered when nothing was added after that signature. The certificate window shows the certificates
  stored inside the signature (often only the signer's); the rest of the chain, which the check finds in the
  Trusted List or online, is not displayed. For `.p7m` and XML files only the signer's certificate is shown.
- Forms: existing calculations run and simple ones can be created; Adobe XFA forms are not supported.
- Web page to PDF needs a Chrome-family browser; Firefox or Safari alone are not enough.
- Fields and bookmarks created automatically are inferred from the look of the page: check them.
- Black-and-white compression uses CCITT G4, not JBIG2; JPEG 2000 images, spot colours and images with a
  `/Decode` entry are left as they are. CMYK images are reduced but stay CMYK. A
  compressed copy of a signed PDF no longer carries a valid signature, and the window says so.
- Conversion rebuilds text, styles, columns, tables and images; missing fonts are replaced and charts become images.

</details>

<a name="network"></a>

### <img src="docs/art/network.svg" width="28" height="28" alt=""> Network

<details>
<summary><b>Show when the network is used</b></summary>

The network is used only for the things below; the document itself is not sent:

- signature verification downloads the Trusted List from AgID and the European Commission and asks the
  certification authorities whether a certificate is revoked (this can be turned off in Settings);
- a timestamp service, if you name one, receives the digest of the signature;
- "Web page to PDF" lets your own browser download the page, with an empty temporary profile;
- OCR languages are downloaded from GitHub when you ask for them.

</details>

<a name="how-far-it-has-been-tested"></a>

### <img src="docs/art/tested.svg" width="28" height="28" alt=""> How far it has been tested

| System | Tested |
|---|---|
| Linux x86_64 | the whole test suite, OCR, conversions, PDF/A, the one-command install on new Debian 13, Ubuntu 24.04, Fedora 43 and Arch systems at every change |
| Linux aarch64, Windows x64, macOS arm64 | packages built on GitHub, with the test suite and the built-in self-check run on those machines |
| In people's hands | installed by the author on a Windows PC, on a Mac and on CachyOS (Arch family, with the one command); no systematic manual testing; screen readers, printers and audio not tried |

<a name="development-and-translations"></a>

### <img src="docs/art/develop.svg" width="28" height="28" alt=""> Development and translations

<details>
<summary><b>Show how to run, test and translate it</b></summary>

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
python -m pergamena
python -m pytest
python packaging/lingue.py      # checks that every language has every text
packaging/build-all.sh          # Linux packages, needs Docker
```

The texts in the code are Italian and act as keys: `tr("Apri…")`. Each language is one file in
`pergamena/assets/lang/`. To fix a translation, edit the value in that file. To add a language, copy `en.json`,
translate the values and add the code to `LANGUAGES` in `pergamena/i18n.py`; `PERGAMENA_LANG=de python -m pergamena`
tries a language without touching the settings.

`pergamena/motore_firme.py` is generated from P7MReader: fixes go there, then
`python packaging/importa_motore.py ../p7mreader`.

Licence AGPL-3.0-or-later. Third-party components are listed in [THIRD-PARTY.md](THIRD-PARTY.md).

</details>

<p align="right"><a href="#english">↑ Back to top</a></p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/divider-dark.svg">
  <img src="docs/art/divider-light.svg" width="900" alt="">
</picture>
</p>

<a name="italiano"></a>

## Italiano

Pergamena apre, annota, modifica, converte, firma e protegge i PDF su Linux, macOS e Windows, con un'app sorella
per Android. I documenti vengono elaborati sul tuo computer; i pochi casi in cui si usa la rete sono elencati in
[Rete](#rete). È un progetto giovane, di un solo autore: prima di farci affidamento leggi
[Limiti noti](#limiti-noti) e [Fin dove è stata provata](#fin-dove-è-stata-provata).

<p align="center"><a href="#novità">Novità</a> · <a href="#funzioni-principali">Funzioni</a> · <a href="#uno-sguardo-da-vicino">Da vicino</a> · <a href="#installazione">Installazione</a> · <a href="#cosa-fa-nel-dettaglio">Dettagli</a> · <a href="#limiti-noti">Limiti noti</a> · <a href="#fin-dove-è-stata-provata">Provata su</a></p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/it/home-dark.png">
  <img src="docs/it/home.png" width="860" alt="La schermata iniziale di Pergamena: una casella per cercare gli strumenti, cinque pulsanti grandi (apri un documento, converti in Word, leggi una scansione, unisci file, firma) e i documenti recenti">
</picture>
</p>

<a name="novità"></a>

### <img src="docs/art/new.svg" width="28" height="28" alt=""> Novità

| Versione | Cosa è cambiato |
|---|---|
| **0.15.0** | Quando cambi una scritta, le lettere che il carattere del documento non ha vengono scritte con la stessa famiglia installata sul computer (stesso peso, corsivo e larghezza) o con quella più vicina; mentre scrivi, l'editor dice quali lettere cambiano carattere. Con alcuni caratteri OpenType le lettere nuove non escono più vuote. |
| **0.14.1** | In un pannello *Firme* stretto i testi non vengono più tagliati a destra. |
| **0.14.0** | Pannello *Firme*: da ogni firma di un PDF si va al suo punto nella pagina, si apre il documento com'era quando è stata messa, si vede e si salva il certificato. |
| **0.13.0** | Strumento **Oggetti** in *Modifica*: linee, riquadri, disegni vettoriali e immagini già nella pagina si scelgono, si spostano, si ridimensionano, si ricolorano e si eliminano, con annulla. È scritto anche [cosa non sa fare](#limiti-noti). |
| **0.12.4** | Il confronto prima e dopo di *Riduci il peso* ingrandisce dal 10% al 3200% con le due metà sullo stesso punto, e la finestra si allarga a tutto schermo. |

La versione pubblicata è la 0.15.0: vedi la [pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest).

<a name="funzioni-principali"></a>

### <img src="docs/art/features.svg" width="28" height="28" alt=""> Funzioni principali

<table>
<tr>
<td width="50%" valign="top"><img src="docs/art/read.svg" width="40" height="40" alt=""><br><b>Lettura</b><br>Schede, miniature, ricerca che tollera gli errori di battitura (anche in una cartella), due viste dello stesso documento, righello, lettura ad alta voce.</td>
<td width="50%" valign="top"><img src="docs/art/annotate.svg" width="40" height="40" alt=""><br><b>Annotazioni e moduli</b><br>Evidenziazioni, note, timbri, penna, forme, misure in scala, compilazione dei moduli, firma e sigla a mano.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/edit.svg" width="40" height="40" alt=""><br><b>Modifica</b><br>Riscrive i paragrafi di testo orizzontale, trova e sostituisce, sposta e cambia le immagini, crea e corregge i collegamenti. Lo strumento Oggetti sposta, ridimensiona, ricolora ed elimina linee, riquadri e disegni vettoriali già nella pagina.</td>
<td width="50%" valign="top"><img src="docs/art/convert.svg" width="40" height="40" alt=""><br><b>Conversione</b><br>Da PDF a Word, LibreOffice, Excel, PowerPoint, EPUB, HTML, Markdown, immagini, e ritorno, con testo scorrevole o impaginazione fedele.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/compress.svg" width="40" height="40" alt=""><br><b>Riduzione del peso</b><br>Preset che puoi cambiare, impostazioni file per file, il peso del risultato mostrato prima di salvare, confronto prima e dopo con zoom.</td>
<td width="50%" valign="top"><img src="docs/art/sign.svg" width="40" height="40" alt=""><br><b>Firma e verifica</b><br>Firma digitale con un certificato in un file (PAdES e CAdES), verifica con Trusted List, revoche e requisiti eIDAS, certificato di chi ha firmato da vedere e salvare.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/batch.svg" width="40" height="40" alt=""><br><b>Molti file insieme</b><br>Converti, riconosci il testo, comprimi, metti filigrane e numeri, dividi, unisci, verifica, firma e stampa intere cartelle.</td>
<td width="50%" valign="top"><img src="docs/art/access.svg" width="40" height="40" alt=""><br><b>Accessibilità</b><br>Quattro temi con contrasto WCAG AA controllato dalle prove, interfaccia fino al 200%, uso da tastiera, nomi per gli screen reader.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/ocr.svg" width="40" height="40" alt=""><br><b>Riconoscimento del testo (OCR)</b><br>Tesseract incluso, con italiano e inglese e altre lingue a richiesta. Prima la pagina viene raddrizzata e ripulita.</td>
<td width="50%" valign="top"><img src="docs/art/shield.svg" width="40" height="40" alt=""><br><b>Protezione</b><br>Oscuramento che rimuove il contenuto, rimozione dei dati nascosti, password AES-256.</td>
</tr>
</table>

<a name="uno-sguardo-da-vicino"></a>

### <img src="docs/art/look.svg" width="28" height="28" alt=""> Uno sguardo da vicino

#### <img src="docs/art/objects.svg" width="24" height="24" alt=""> Modificare ciò che è già nella pagina

Lo strumento Oggetti sceglie linee, riquadri, disegni vettoriali e immagini che fanno parte del PDF. Un clic ne prende uno, Maiusc aggiunge, un riquadro trascinato ne prende tanti, il doppio clic prende un disegno intero, per esempio un logo. Poi si trascina, si ridimensiona dall'angolo, si elimina, o si cambiano colore e spessore. Il resto della pagina non viene riscritto, e ogni passo si annulla.

<p align="center"><img src="docs/it/objects.png" width="860" alt="Una fattura aperta in Modifica con lo strumento Oggetti: il logo, fatto di più tratti, è scelto come un solo disegno, con la maniglia per ridimensionarlo nell'angolo"></p>

#### <img src="docs/art/convert.svg" width="24" height="24" alt=""> Conversione

Da PDF a Word, LibreOffice, Excel, PowerPoint, EPUB, HTML e Markdown. Per i documenti di testo scegli se il testo scorre o se ogni riquadro resta dov'era; le pagine di un altro formato si possono adattare ad A4.

<p align="center"><img src="docs/it/convert.png" width="560" alt="La finestra di conversione: formato, impaginazione, pagine da 1 a 12 e l'opzione per adattare le pagine ad A4"></p>

#### <img src="docs/art/compress.svg" width="24" height="24" alt=""> Riduzione del peso

Preset che puoi modificare, impostazioni file per file e il peso del risultato calcolato prima di salvare. Testo e disegni non diventano mai immagini.

<p align="center"><img src="docs/it/compress.png" width="760" alt="La finestra Riduci il peso: i file con il peso di adesso e quello dopo, il preset scelto e l'opzione del peso massimo"></p>

Prima di salvare puoi confrontare ogni pagina prima e dopo, ingrandita fino al 3200%, con le due metà sullo stesso punto.

<p align="center"><img src="docs/it/zoom.png" width="760" alt="Il confronto prima e dopo al 300%: lo stesso dettaglio della foto di una tazzina di caffè nelle due metà, 723 KB prima e 32 KB dopo"></p>

#### <img src="docs/art/batch.svg" width="24" height="24" alt=""> Molti file insieme

Una sola operazione su un'intera cartella: convertire, riconoscere il testo, comprimere, mettere filigrane e numeri, dividere, unire, verificare, firmare o stampare. Gli originali non vengono sovrascritti.

<p align="center"><img src="docs/it/batch.png" width="680" alt="La finestra Lavora su molti file: l'operazione Converti in Word, dove mettere i risultati e un elenco di cinque PDF"></p>

#### <img src="docs/art/compare.svg" width="24" height="24" alt=""> Confronto fra due versioni

Due versioni affiancate, con le differenze nel testo e nella grafica segnate ed elencate.

<p align="center"><img src="docs/it/compare.png" width="860" alt="Due versioni di una relazione affiancate, con le parole cambiate segnate a colori e le miniature delle pagine a sinistra"></p>

#### <img src="docs/art/annotate.svg" width="24" height="24" alt=""> Annotazioni

Evidenziazioni, note, timbri, penna, forme e misure in scala. Qui con il tema scuro.

<p align="center"><img src="docs/it/dark.png" width="860" alt="Una relazione aperta con il tema scuro e gli strumenti per annotare: evidenziatore, nota, timbro, penna e forme"></p>

#### <img src="docs/art/sign.svg" width="24" height="24" alt=""> Le firme di un PDF firmato

Il pannello *Firme* elenca chi ha firmato e l'esito di ogni controllo. Da una firma si va al suo punto nella pagina, si apre il documento com'era quando è stato firmato, si vede o si salva il certificato. L'esempio usa certificati di prova, quindi l'esito è «non valida».

<p align="center"><img src="docs/it/signatures.png" width="860" alt="Un verbale firmato con il pannello Firme a sinistra: due firmatari, l'esito dei controlli, il pulsante Azioni e la prima firma incorniciata nella pagina"></p>

<a name="installazione"></a>

### <img src="docs/art/install.svg" width="28" height="28" alt=""> Installazione

Scegli il tuo sistema. Per ognuno c'è un solo comando che scarica e installa Pergamena, e una via manuale per chi
preferisce scaricare il file dalla [pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest). Tutto è a 64 bit, e i file non sono
firmati: leggi la nota sotto ogni sistema.

| Sistema | Un solo comando | Oppure scarichi |
|---|---|---|
| [Linux](#linux-it) | `curl … install.sh \| bash` | `.deb`, `.rpm` o `.pkg.tar.zst` |
| [Windows](#windows-it) | `irm … install.ps1 \| iex` | setup `.exe`, `.zip` portatile, o `.msi` per molti PC |
| [macOS](#macos-it) | `curl … install.sh \| bash` | `.zip` con l'app (bloccata da Gatekeeper) |

<a name="linux-it"></a>

#### <img src="docs/art/linux.svg" width="24" height="24" alt=""> Linux

Incolla questa riga in un terminale:

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

Lo script riconosce la famiglia della distribuzione (Debian, Ubuntu e Mint; Fedora; Arch, CachyOS, Manjaro ed EndeavourOS) e
il processore (x86_64 o aarch64), scarica il pacchetto giusto dell'ultima versione, ne controlla l'impronta SHA-256
e lo installa con il gestore dei pacchetti, che ti chiede la password. Poi Pergamena compare nel menu delle
applicazioni.

- **Serve**: `curl`, e un sistema a 64 bit con glibc 2.39 o successiva, cioè Debian 13, Ubuntu 24.04, Mint 22,
  Fedora 43, Arch, o versioni successive.
- **Aggiornare**: ripeti la stessa riga.
- **Togliere**: la stessa riga con `--uninstall` in fondo:

  ```bash
  curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash -s -- --uninstall
  ```

<details>
<summary><b>A mano: scarica il pacchetto e installalo</b></summary>

Scarica dalla [pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) il solo file della tua distribuzione, poi lancia il solo
comando che lo riguarda, nella cartella in cui si trova il file. I file con `amd64` o `x86_64` nel nome sono per i
processori Intel e AMD, quelli con `arm64` o `aarch64` per ARM.

Debian, Ubuntu, Mint (file che finisce in `.deb`):

```bash
sudo apt install ./pergamena_*.deb
```

Fedora (file che finisce in `.rpm`):

```bash
sudo dnf install ./pergamena-*.rpm
```

Arch, Manjaro, EndeavourOS (file che finisce in `.pkg.tar.zst`):

```bash
sudo pacman -U ./pergamena-*.pkg.tar.zst
```

Il pacchetto Fedora non è firmato, quindi `dnf` può chiedere una conferma.

</details>

<a name="windows-it"></a>

#### <img src="docs/art/windows.svg" width="24" height="24" alt=""> Windows 11 e 10 (64 bit)

**Con il setup.** Scarica `Pergamena-…-windows-x64-setup.exe` dalla
[pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) e aprilo.
Installa per tutto il computer, in Programmi, oppure solo per te, senza diritti di amministratore. Per aggiornare apri il setup
della versione nuova. Per toglierla: Impostazioni > App. I dettagli e le opzioni silenziose sono nella
[guida al setup](docs/it/windows-setup.md).

**Con un solo comando.** Apri PowerShell e incolla questa riga. Non servono diritti di amministratore.

```powershell
irm https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.ps1 | iex
```

Lo script scarica [uv](https://docs.astral.sh/uv/), una copia privata di Python e le librerie (circa 250 MB) nella
tua cartella utente, poi controlla che tutto funzioni. Pergamena compare nel menu Start e in «Apri con». Per
aggiornare ripeti la riga. Per toglierla: Impostazioni > App.

**Senza installare.** Scarica `Pergamena-…-windows-x64.zip`, estrailo dove vuoi e apri `pergamena.exe` dentro la
cartella. Per toglierla basta cancellare la cartella.

**Su molti PC.** `Pergamena-…-windows-x64.msi` è per i criteri di gruppo, gli script e strumenti simili: la
[guida all'MSI](docs/it/windows-msi.md) spiega i parametri.

Nessuno di questi file è firmato, quindi la prima volta Windows SmartScreen mostra un avviso: scegli «Ulteriori
informazioni», poi «Esegui comunque».

<a name="macos-it"></a>

#### <img src="docs/art/mac.svg" width="24" height="24" alt=""> macOS 14 o successivo (Apple silicon)

Apri il Terminale e incolla questa riga:

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

Lo script crea `Pergamena.app` sul tuo Mac e la mette in Applicazioni; ci vogliono alcuni minuti e servono gli
strumenti a riga di comando di Apple (se mancano, dice come averli). Per aggiornare ripeti la riga. Per toglierla,
trascina l'app nel Cestino.

È la via consigliata perché l'app non è firmata con un certificato Apple: quella creata sul tuo Mac funziona,
mentre `Pergamena-…-macos-arm64.zip` già pronta nella [pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases/latest) viene fermata da
Gatekeeper quando la si scarica con un browser. Non esiste una versione per i Mac Intel.

#### <img src="docs/art/android.svg" width="24" height="24" alt=""> Android (telefoni e tablet, da Android 8)

Vedi [android/](android/README.md). Stesse sei lingue, stesso
aspetto, lettura, annotazioni, modifica, scansione con OCR, firma e verifica. È stata provata solo con Android
simulato, mai su un dispositivo vero.

<a name="iphone-e-ipad"></a>

#### iPhone e iPad: non in programma

Non esiste una versione per iOS o iPadOS, e non è in programma. I motivi:

- **Farla arrivare su un dispositivo.** Fuori dall'App Store, un'app installata con un account Apple gratuito
  [smette di aprirsi dopo 7 giorni e su un dispositivo ce ne stanno solo 3](https://faq.altstore.io/altstore-world/your-altstore).
  Distribuirla da un sito è permesso nell'UE solo alle organizzazioni che rispettano i
  [criteri di Apple](https://developer.apple.com/support/web-distribution-eu), per esempio la quotazione in borsa,
  una lettera di credito da un milione di dollari o un'app con più di un milione di installazioni l'anno: un
  progetto di una sola persona non ne rispetta nessuno.
- **La licenza.** Pergamena è AGPL perché lo è la libreria PDF su cui si basa (MuPDF). Nel 2010 la Free Software
  Foundation ha ritenuto le condizioni dell'App Store incompatibili con la GPL, e un
  [programma GPL è stato tolto dallo store](https://lwn.net/Articles/391423). Se questo valga ancora oggi per
  un'app AGPL non è stato verificato con un legale, quindi lo store non è una strada su cui contare.
- **Il lavoro.** Il codice Android non si può riusare: sarebbe un'app nuova, scritta quasi da zero, e senza un
  dispositivo Apple su cui provarla.

<details>
<summary><b>Processori e programmi facoltativi</b></summary>

Tutto è a 64 bit; non esistono versioni a 32 bit.

| Sistema | Intel e AMD (x86_64) | ARM a 64 bit |
|---|---|---|
| Linux | pacchetti deb, rpm e Arch | pacchetti deb, rpm e Arch (aarch64) |
| Windows | setup, MSI, `install.ps1`, oppure la cartella portatile | la stessa versione x64, che Windows 11 per ARM fa girare in emulazione |
| macOS | non previsto: le librerie usate non si pubblicano più per i Mac Intel | Apple silicon (M1 e successivi) |

Alcune funzioni usano programmi già presenti nel sistema; se ne manca uno, Pergamena dice come averlo.

| Per | Windows | macOS (con [Homebrew](https://brew.sh)) |
|---|---|---|
| Word, Excel, PowerPoint: LibreOffice | `winget install -e --id TheDocumentFoundation.LibreOffice` | `brew install --cask libreoffice` |
| PDF/A: Ghostscript | `winget install -e --id ArtifexSoftware.GhostScript` | `brew install ghostscript` |

Il riconoscimento del testo (Tesseract) è già dentro Pergamena con italiano e inglese; le altre lingue si scaricano
dalla finestra dell'OCR. Su Arch voce e PDF/A arrivano con `sudo pacman -S speech-dispatcher espeak-ng ghostscript`.

</details>

<details>
<summary><b>Creare i pacchetti Linux dai sorgenti</b></summary>

Serve solo se vuoi costruire i pacchetti da te. Richiede Docker, `dpkg-deb` e `rpmbuild` (su Debian e Ubuntu:
`sudo apt install docker.io dpkg-dev rpm`), e crea i pacchetti per il processore della macchina su cui gira.

```bash
git clone https://github.com/KonjikiNoYami1991/pergamena
cd pergamena
packaging/build-all.sh
```

I tre pacchetti (`.deb`, `.rpm`, `.pkg.tar.zst`) finiscono in `dist/`; installa quello della tua distribuzione come
descritto in «A mano» qui sopra.

</details>

<a name="lingua-tema-e-grandezza-dei-testi"></a>

### <img src="docs/art/language.svg" width="28" height="28" alt=""> Lingua, tema e grandezza dei testi

- **Lingua**: italiano, inglese, francese, tedesco, spagnolo e portoghese (del Brasile). Pergamena segue la lingua
  del computer e, se non è fra queste, usa l'inglese. Puoi sceglierne un'altra in *Impostazioni > Lingua*: vale
  dalla prossima apertura del programma.
- **Chiaro, scuro e alto contrasto** seguono il sistema, e cambiano subito quando cambia lui.
- **La grandezza dei testi** segue quella scelta nel computer (letta all'avvio), oppure ne fissi una dal 90% al 200%.
- **Intervalli di pagine**: ovunque uno strumento chieda quali pagine, non toccare nulla
  significa *tutte*. Due caselle numeriche, *da* e *a*, partono dalla prima e dall'ultima pagina; per le pagine
  sparse c'è l'elenco, per esempio `1-3, 5, 8-`.

Francese, tedesco, spagnolo e portoghese sono stati tradotti da chi ha scritto il codice e non sono ancora stati
riletti da madrelingua: le correzioni sono benvenute.

<a name="cosa-fa-nel-dettaglio"></a>

### <img src="docs/art/details.svg" width="28" height="28" alt=""> Cosa fa, nel dettaglio

<details>
<summary><b>Mostra l'elenco completo</b></summary>

- **Leggi**: schede, miniature, ricerca che perdona gli errori e può coprire un'intera cartella, una o due pagine,
  due viste dello stesso documento, avanti e indietro fra i punti visitati, scorrimento automatico, stampa.
- **Segnalibri**: si rinominano, si riordinano, si annidano o si creano da soli dai titoli.
- **Annota**: evidenzia testo o aree, note, richiami, timbri, penna, forme, nuvole di revisione, misure in scala.
  I commenti hanno risposte, stato, filtro e un riepilogo in HTML, CSV o testo.
- **Compila e firma**: campi con Tab e Spazio; spunte, croci e data dove i campi non ci sono; firma e sigla a mano.
  Crea anche i campi, riconoscendo da sola righe e caselle, compresi quelli che si calcolano da soli (somma,
  prodotto, media, minimo, massimo) e continuano a funzionare in Acrobat.
- **Firma digitale** con un certificato in un file .p12 o .pfx: PDF firmato (PAdES) o busta .p7m (CAdES), marca
  temporale e validità a lungo termine. Anche su molti file: la password una volta sola, un esito per ogni file, si
  riprovano solo quelli non riusciti. Ogni firma viene controllata prima di essere salvata.
- **Modifica**: riscrive i paragrafi con stile, colore, allineamento ed elenchi; trova e sostituisce; sposta,
  ridimensiona, allinea e cambia le immagini; sceglie gli oggetti grafici già nella pagina (uno, tanti con Maiusc o
  con un riquadro, un disegno intero con il doppio clic) per spostarli, ridimensionarli, ricolorarli o eliminarli,
  con annulla; crea e corregge i collegamenti. Il testo cambiato mantiene il carattere del documento; per le
  lettere che quel carattere non ha si usa la stessa famiglia presente sul computer.
- **Pagine**: riordina, ruota, elimina, duplica, inserisce, estrae, unisce, ritaglia, filigrana, numeri,
  intestazioni, carta intestata, più pagine per foglio, opuscolo, poster. Divide per pagine, intervalli, segnalibri,
  pagine vuote o peso.
- **Converti**: da PDF a Word, ODT, RTF, Excel, PowerPoint, EPUB, HTML, Markdown, testo e immagini rispettando lo
  stile; da Word, Excel, PowerPoint, immagini, testo, Markdown e pagine web a PDF; OCR, raddrizzamento, scala di
  grigi, PDF/A-2b. Per Word e LibreOffice scegli l'impaginazione: *scorrevole* (comoda da riscrivere), *fedele*
  (ogni riquadro al suo posto, per manuali e volantini) oppure *automatica*. In PowerPoint le pagine molto
  disegnate restano com'erano. Le pagine di un altro formato, come Letter, si possono adattare ad A4.
- **L'OCR** prima prepara la pagina: la raddrizza, la gira dal verso giusto, toglie ombre, carta colorata e i
  puntini dei fax. Sul nostro banco di 43 pagine con testo noto (39 costruite e rovinate apposta, quindi non
  sostituisce una prova sulle tue scansioni) i caratteri sbagliati sono scesi dal 14,9% allo 0,9%. Restano deboli
  le foto curve di un libro aperto (dal 3 al 9% di errori).
- **Riduci il peso**: una finestra sola per uno o molti PDF, preset che puoi modificare e aggiungere, i parametri
  in vista, impostazioni file per file, un peso massimo da rispettare e il confronto prima e dopo. Le foto usano
  jpegli e MozJPEG; disegni e bianco e nero restano senza perdita; il testo non diventa mai immagine. Se vuoi, una
  **cartella sorvegliata** alleggerisce da sola ogni PDF che ci metti.
- **Da pagina web a PDF** con il browser della famiglia di Chrome che hai già, con testo vero e collegamenti.
- **Fatture elettroniche**: apre XML e `.p7m` della FatturaPA in forma leggibile, con gli allegati.
- **Proteggi**: oscuramento che elimina il contenuto, pulizia dei dati nascosti, password AES-256.
- **Verifica le firme** di PDF, `.p7m`, `.p7s` e XML con il motore di
  [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader): integrità, catena di fiducia, Trusted List AgID,
  revoche, marche temporali, requisiti eIDAS, rapporto da salvare. Per le firme dentro un PDF il pannello porta
  anche al punto in cui la firma è disegnata, apre il documento com'era quando quella firma è stata messa, e mostra
  il certificato di chi ha firmato, che si può salvare in .cer o .pem.
- **Confronta** due versioni affiancate, con l'elenco delle differenze di testo e grafica.

`Ctrl+K` trova ogni comando scrivendone il nome. `F1` elenca le scorciatoie.

</details>

<a name="accessibilità"></a>

### <img src="docs/art/access.svg" width="28" height="28" alt=""> Accessibilità

Quattro temi con contrasto WCAG AA verificato dai test, interfaccia fino al 200%, colori della pagina a scelta,
righello di lettura, pannello **Lettura facile** (F7) con testo ingrandibile, lettura ad alta voce (F8) e nomi dei
controlli esposti agli screen reader in ogni lingua. Ciò che si trascina si può fare anche con due tocchi, e gli
strumenti di disegno funzionano da tastiera. Prove automatiche aprono ogni finestra in ciascuna lingua e falliscono
se un'etichetta è tagliata o un controllo non ha nome.

<a name="limiti-noti"></a>

### <img src="docs/art/limits.svg" width="28" height="28" alt=""> Limiti noti

<details>
<summary><b>Mostra i limiti noti</b></summary>

- Cambiando una scritta, il carattere del documento resta solo per le lettere che il documento contiene già: di
  solito i PDF incorporano soltanto le lettere usate. Per quelle nuove Pergamena cerca la stessa famiglia sul tuo
  computer, poi un carattere con le stesse misure (Liberation per Arial e Times, Carlito per Calibri), poi il più
  simile, e mentre scrivi dice in quale caso sei. Se la famiglia non è installata le parole nuove hanno un aspetto
  diverso: installa quel carattere, oppure aspettati un cambiamento visibile. Una parola non viene mai scritta metà
  con un carattere e metà con un altro, quindi una parola con una sola lettera mancante cambia carattere per
  intero. I caratteri Type 3 non vengono mai riusati.
- Le date si scrivono giorno/mese/anno in tutte le lingue, e gli importi delle fatture restano nel formato italiano.
- La lingua cambia alla prossima apertura, non subito. La grandezza dei testi del sistema si legge all'avvio.
- La modifica del testo lavora su testo orizzontale; bordi di tabella e immagini non si spostano con il testo.
- Lo strumento Oggetti sposta, ridimensiona ed elimina linee, riquadri, disegni vettoriali e immagini già nella
  pagina, e cambia colore e spessore ai tracciati. Cosa non fa: non ruota gli oggetti; non cambia la forma di un
  tracciato punto per punto; il testo si tocca solo con lo strumento del testo, quindi un logo fatto di testo vero
  non viene preso; le sfumature di colore non si possono scegliere; un oggetto sotto una maschera di ritaglio non
  si può trascinare fuori dalla maschera (lo strumento lo dice, e si può spostare tutto il disegno ritagliato); un
  disegno salvato come blocco unico si sposta solo intero, a meno che copra quasi tutta la pagina; ridimensionando
  un oggetto, lo spessore del tratto cambia in proporzione; il nuovo colore è sempre RGB, anche nei documenti
  CMYK; dove gli oggetti si sovrappongono il clic prende il più piccolo, e Tab li scorre tutti; le pagine con più di 20.000 oggetti sono
  rifiutate. Quali tratti fanno parte dello stesso disegno è una stima, basata su come è scritto il file e su cosa
  si tocca: controlla la selezione prima di spostare.
- Firma digitale solo con un certificato in un file. Smart card, chiavette e firma remota dei provider non ci sono:
  usa il programma del provider, poi verifica qui il risultato. La firma a mano è solo un disegno.
- La verifica delle firme è tecnica: Pergamena non è un servizio di convalida qualificato (art. 33 eIDAS).
- Pannello Firme: una firma senza aspetto visibile non ha un punto a cui andare, e il pannello lo dice. Il
  documento "com'era" a una firma è una copia da consultare: in quella scheda le sue firme non vengono
  controllate, e non viene proposto quando dopo quella firma non è stato aggiunto nulla. La finestra del
  certificato mostra i certificati chiusi dentro la firma (spesso solo quello di chi ha firmato); il resto della
  catena, che il controllo trova nella Trusted List o in rete, non è mostrato. Per i file `.p7m` e XML si vede
  solo il certificato di chi ha firmato.
- Moduli: i calcoli già presenti vengono eseguiti e se ne creano di semplici; i moduli XFA di Adobe non sono
  supportati.
- Da pagina web a PDF richiede un browser della famiglia di Chrome: Firefox o Safari da soli non bastano.
- Campi e segnalibri creati da soli sono dedotti dall'aspetto della pagina: vanno controllati.
- Il bianco e nero si comprime con CCITT G4 e non JBIG2; le immagini JPEG 2000, con colori speciali o con una
  voce `/Decode` restano come sono. Le immagini CMYK si alleggeriscono restando CMYK. La copia
  compressa di un PDF firmato non conserva la validità della firma, e la finestra lo ricorda.
- La conversione ricostruisce testo, stili, colonne, tabelle e immagini; i caratteri mancanti vengono sostituiti e i
  grafici diventano immagini.

</details>

<a name="rete"></a>

### <img src="docs/art/network.svg" width="28" height="28" alt=""> Rete

<details>
<summary><b>Mostra quando si usa la rete</b></summary>

La rete serve solo a queste cose; il documento in sé non viene inviato:

- la verifica delle firme scarica la Trusted List da AgID e dalla Commissione europea e chiede alle autorità di
  certificazione se un certificato è revocato (si spegne in Impostazioni);
- il servizio di marca temporale, se ne indichi uno, riceve l'impronta della firma;
- «Da pagina web a PDF» fa scaricare la pagina al tuo browser, con un profilo vuoto e temporaneo;
- le lingue dell'OCR si scaricano da GitHub quando le chiedi.

</details>

<a name="fin-dove-è-stata-provata"></a>

### <img src="docs/art/tested.svg" width="28" height="28" alt=""> Fin dove è stata provata

| Sistema | Provato |
|---|---|
| Linux x86_64 | tutte le prove automatiche, OCR, conversioni, PDF/A, il comando unico di installazione su sistemi Debian 13, Ubuntu 24.04, Fedora 43 e Arch appena creati, a ogni modifica |
| Linux aarch64, Windows x64, macOS arm64 | pacchetti costruiti su GitHub, con le prove automatiche e il controllo interno eseguiti su quelle macchine |
| In mano alle persone | installata dall'autore su un PC Windows, su un Mac e su CachyOS (famiglia Arch, con il comando unico); nessuna prova manuale sistematica; screen reader, stampanti e audio non provati |

<a name="sviluppo-e-traduzioni"></a>

### <img src="docs/art/develop.svg" width="28" height="28" alt=""> Sviluppo e traduzioni

<details>
<summary><b>Mostra come avviarla, provarla e tradurla</b></summary>

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
python -m pergamena
python -m pytest
python packaging/lingue.py      # controlla che ogni lingua abbia tutti i testi
packaging/build-all.sh          # pacchetti Linux, serve Docker
```

I testi nel codice sono in italiano e fanno da chiave: `tr("Apri…")`. Ogni lingua è un file in
`pergamena/assets/lang/`. Per correggere una traduzione si cambia il valore in quel file. Per aggiungere una lingua
si copia `en.json`, si traducono i valori e si aggiunge il codice a `LANGUAGES` in `pergamena/i18n.py`;
`PERGAMENA_LANG=de python -m pergamena` prova una lingua senza toccare le impostazioni.

`pergamena/motore_firme.py` si genera da P7MReader: le correzioni si fanno lì, poi
`python packaging/importa_motore.py ../p7mreader`.

Licenza AGPL-3.0-or-later. Componenti di terze parti in [THIRD-PARTY.md](THIRD-PARTY.md).

</details>

<p align="right"><a href="#italiano">↑ Torna su</a></p>
