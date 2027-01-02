# Ricetta PyInstaller per Pergamena.app (install.sh e la pubblicazione) e per la cartella portatile di Windows.
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent
version = re.search(r'__version__ = "([^"]+)"', (root / "pergamena" / "__init__.py").read_text(encoding="utf-8"))[1]
datas = [(str(root / "pergamena" / "assets"), "pergamena/assets")]
for package in ("pyhanko", "docx", "tzdata"):
    datas += collect_data_files(package)

a = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root)],
    datas=datas,
    hiddenimports=[*collect_submodules("pyhanko"), *collect_submodules("zopfli"),
                   *collect_submodules("mozjpeg_lossless_optimization"), "pyjpegli", "tesserocr"],
    excludes=["pymupdf.layout", "pymupdf4llm", "pymupdf_layout", "onnxruntime", "networkx", "tkinter",
              "PySide6.QtQml", "PySide6.QtQuick"],
)
a.datas = [d for d in a.datas if not re.search(r"translations[/\\](?!qt\w*_(?:it|en|fr|de|es|pt\w*)\.qm)[^/\\]+\.qm$", d[0])]
about = None
if sys.platform == "win32":         # il nome che Windows mostra in Proprietà, «Apri con» e Gestione attività
    from PyInstaller.utils.win32 import versioninfo as v
    numbers = tuple(int(n) for n in version.split(".")) + (0,) * (4 - len(version.split(".")))
    words = {"ProductName": "Pergamena", "FileDescription": "Pergamena", "CompanyName": "Pergamena",
             "ProductVersion": version, "FileVersion": version, "OriginalFilename": "pergamena.exe",
             "LegalCopyright": "AGPL-3.0-or-later"}
    about = v.VSVersionInfo(
        ffi=v.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[v.StringFileInfo([v.StringTable("040904B0", [v.StringStruct(k, w) for k, w in words.items()])]),
              v.VarFileInfo([v.VarStruct("Translation", [0x0409, 1200])])])
windows_icon = Path(DISTPATH) / "pergamena.ico"
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="pergamena", console=False, upx=False, version=about,
          icon=str(windows_icon) if sys.platform == "win32" and windows_icon.exists() else None)
folder = COLLECT(exe, a.binaries, a.datas, name="pergamena", upx=False)

if sys.platform == "darwin":
    def kind(name, extensions, role, uti=()):
        out = {"CFBundleTypeName": name, "CFBundleTypeRole": role, "LSHandlerRank": "Alternate",
               "CFBundleTypeExtensions": extensions}
        return {**out, "LSItemContentTypes": list(uti)} if uti else out

    app = BUNDLE(
        folder,
        name="Pergamena.app",
        icon=str(Path(DISTPATH) / "pergamena.icns"),
        bundle_identifier="io.github.pergamena_pdf.Pergamena",
        version=version,
        info_plist={
            "CFBundleDisplayName": "Pergamena",
            "CFBundleDevelopmentRegion": "it",
            "CFBundleLocalizations": ["it"],
            "LSMinimumSystemVersion": "14.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "CFBundleDocumentTypes": [
                kind("Documento PDF", ["pdf"], "Editor", ("com.adobe.pdf",)),
                kind("Documento firmato", ["p7m", "p7s"], "Viewer"),
                kind("Documento XPS o EPUB", ["xps", "epub"], "Viewer"),
            ],
        },
    )
