# Componenti di terze parti

| Componente | Licenza | Uso |
|---|---|---|
| [PyMuPDF / MuPDF](https://github.com/pymupdf/pymupdf) | AGPL-3.0 (o commerciale Artifex) | lettura, disegno e modifica dei PDF |
| [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader) | GPL-3.0 | motore di verifica delle firme (`pergamena/motore_firme.py`) |
| [Trusted List AgID](https://eidas.agid.gov.it/TL/TSL-IT.xml) | dato pubblico | copia di riserva dell'elenco dei prestatori qualificati |
| [lxml](https://pypi.org/project/lxml/), [certifi](https://pypi.org/project/certifi/) | BSD-3-Clause, MPL-2.0 | firme XML, certificati radice |
| [Qt 6 / PySide6](https://pypi.org/project/PySide6/) | LGPL-3.0 | interfaccia |
| [pyHanko](https://pypi.org/project/pyHanko/) | MIT | firme digitali |
| [python-pkcs11](https://pypi.org/project/python-pkcs11/) | MIT | smart card e chiavette di firma |
| [aruba-firma-digitale-remota-otp](https://github.com/diegofanesi/aruba-firma-digitale-remota-otp) di Diego Fanesi | MIT | da qui viene il modo di parlare con la firma remota Aruba; il codice è riscritto |
| [jpegli](https://github.com/google/jpegli) con [pyjpegli](https://pypi.org/project/pyjpegli/) | BSD-3-Clause | JPEG più leggeri a pari qualità, per ridurre il peso |
| [MozJPEG](https://github.com/mozilla/mozjpeg) con [mozjpeg-lossless-optimization](https://pypi.org/project/mozjpeg-lossless-optimization/) | BSD-3-Clause, IJG | riordino dei JPEG senza perdita |
| [Zopfli](https://github.com/google/zopfli) con [py-zopfli](https://pypi.org/project/zopfli/) | Apache-2.0 | compressione massima di testo e caratteri |
| [cryptography](https://pypi.org/project/cryptography/) | Apache-2.0 o BSD-3-Clause | crittografia usata da pyHanko |
| [python-docx](https://pypi.org/project/python-docx/), [openpyxl](https://pypi.org/project/openpyxl/) | MIT | esportazione in Word ed Excel |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) con [tesserocr](https://pypi.org/project/tesserocr/) | Apache-2.0, MIT | riconoscimento del testo |
| [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast) | Apache-2.0 | lingue per l'OCR: italiano e inglese inclusi |
| [Lucide](https://lucide.dev) | ISC | icone |
| [Inter](https://github.com/rsms/inter), [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next) | OFL-1.1 | caratteri |
| [Caveat](https://github.com/googlefonts/caveat), [Great Vibes](https://github.com/googlefonts/great-vibes) | OFL-1.1 | firma scritta (sottoinsieme latino) |
| [PyInstaller](https://pyinstaller.org) | GPL-2.0 con eccezione | creazione del programma autonomo |

Ghostscript, LibreOffice, speech-dispatcher ed espeak-ng, se presenti, sono programmi separati del sistema.
MuPDF è AGPL: chi distribuisce Pergamena o una versione modificata deve offrire anche i sorgenti.
Le licenze dei componenti Android sono in [android/README.md](android/README.md).
