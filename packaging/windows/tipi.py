"""Da tipi.json alle righe di registro per il setup (Inno Setup) e per l'MSI (WiX). Lo chiama build.ps1.

Uso: python packaging/windows/tipi.py cartella     scrive cartella/tipi.iss e cartella/tipi.wxs
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

LANGUAGES = ("en", "it", "fr", "de", "es", "pt")
ABOUT = "PDF reader and editor"


def kinds() -> dict[str, dict]:
    data = json.loads((Path(__file__).parent / "tipi.json").read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if k != "_"}


def rows(name, about) -> list[tuple[str, str, str]]:
    """(chiave, nome, valore) sotto HKLM o HKCU. `{exe}` è il percorso del programma."""
    classes, caps = r"Software\Classes", r"Software\Pergamena\Capabilities"
    app = rf"{classes}\Applications\pergamena.exe"
    command = '"{exe}" "%1"'
    out = [(caps, "ApplicationName", "Pergamena"), (caps, "ApplicationDescription", about),
           (caps, "ApplicationIcon", "{exe},0"),
           (r"Software\RegisteredApplications", "Pergamena", caps),
           (r"Software\Microsoft\Windows\CurrentVersion\App Paths\pergamena.exe", "", "{exe}"),
           (app, "FriendlyAppName", "Pergamena"), (rf"{app}\DefaultIcon", "", "{exe},0"),
           (rf"{app}\shell\open\command", "", command)]
    for prog, kind in kinds().items():
        key = rf"{classes}\{prog}"
        out += [(key, "", name(prog, kind)), (key, "FriendlyTypeName", name(prog, kind)),
                (rf"{key}\DefaultIcon", "", "{exe},0"),
                (rf"{key}\Application", "ApplicationName", "Pergamena"),
                (rf"{key}\Application", "ApplicationIcon", "{exe},0"),
                (rf"{key}\shell\open\command", "", command)]
        for ext in kind["types"]:
            out += [(rf"{classes}\{ext}\OpenWithProgids", prog, ""), (rf"{caps}\FileAssociations", ext, prog),
                    (rf"{app}\SupportedTypes", ext, "")]
    return out


def inno() -> str:
    def label(prog: str) -> str:
        return prog.replace(".", "")
    lines = ["; creato da tipi.py", "[CustomMessages]"]
    lines += [f"{lang}.{label(prog)}={kind[lang]}" for lang in LANGUAGES for prog, kind in kinds().items()]
    lines.append("[Registry]")
    own = [r"Software\Pergamena\Capabilities", r"Software\Classes\Applications\pergamena.exe",
           r"Software\Microsoft\Windows\CurrentVersion\App Paths\pergamena.exe",
           *(rf"Software\Classes\{prog}" for prog in kinds())]
    # la voce che toglie una chiave viene prima: così si toglie tutta, con ciò che contiene
    lines += [f'Root: HKA; Subkey: "{key}"; Flags: uninsdeletekey; Tasks: assoc' for key in own]
    for key, name, value in rows(lambda prog, _: f"{{cm:{label(prog)}}}", "{cm:About}"):
        text = value.replace("{exe}", r"{app}\pergamena.exe").replace('"', '""')
        shared = not any(key == k or key.startswith(k + "\\") for k in own)
        flags = "; Flags: uninsdeletevalue uninsdeletekeyifempty" if shared and "Registered" not in key else (
            "; Flags: uninsdeletevalue" if shared else "")
        if shared and key.endswith("OpenWithProgids"):      # si disinstalla dall'ultima riga alla prima
            above = key.rpartition("\\")[0]
            lines.append(f'Root: HKA; Subkey: "{above}"; Flags: uninsdeletekeyifempty; Tasks: assoc')
        lines.append(f'Root: HKA; Subkey: "{key}"; ValueType: string; ValueName: "{name}"; ValueData: "{text}"'
                     f"{flags}; Tasks: assoc")
    return "\n".join(lines) + "\n"


def wix() -> str:
    def quote(text: str) -> str:
        return text.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    lines = ['<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs"><Fragment>',
             '<ComponentGroup Id="Types" Directory="INSTALLFOLDER">',
             '<Component Id="Associations" Guid="F608DAE2-715E-4FB0-A293-AEBDCF304118" '
             'Condition="NOT (FILEASSOC = &quot;0&quot;)">']
    for n, (key, name, value) in enumerate(rows(lambda _, kind: kind["en"], ABOUT)):
        named = f'Name="{name}" ' if name else ""
        first = ' KeyPath="yes"' if n == 0 else ""
        text = quote(value.replace("{exe}", "[#PergamenaExe]"))
        lines.append(f'<RegistryValue Root="HKLM" Key="{key}" {named}Value="{text}"{first} />')
    return "\n".join([*lines, "</Component></ComponentGroup></Fragment></Wix>"]) + "\n"


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    (folder / "tipi.iss").write_text(inno(), encoding="utf-8-sig")
    (folder / "tipi.wxs").write_text(wix(), encoding="utf-8")
