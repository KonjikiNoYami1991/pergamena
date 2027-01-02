"""La pagina di una versione: i file che nomina sono quelli che il flusso costruisce, in tutte e due le lingue."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "packaging"))
import release_notes  # noqa: E402

import pergamena  # noqa: E402


def test_notes_name_every_package_and_both_languages():
    text = release_notes.notes()
    v = pergamena.__version__
    for name in (f"pergamena_{v}_amd64.deb", f"pergamena_{v}_arm64.deb", f"pergamena-{v}-1.x86_64.rpm",
                 f"pergamena-{v}-1.aarch64.rpm", f"pergamena-{v}-1-x86_64.pkg.tar.zst",
                 f"pergamena-{v}-1-aarch64.pkg.tar.zst", f"Pergamena-{v}-windows-x64.zip",
                 f"Pergamena-{v}-windows-x64-setup.exe", f"Pergamena-{v}-windows-x64.msi",
                 f"Pergamena-{v}-macos-arm64.zip"):
        assert text.count(f"/releases/download/v{v}/{name})") == 2, name
    assert "## What's new" in text and "### Novità" in text and "SHA256SUMS" in text
    assert "not signed" in text and "non sono firmati" in text
    assert pergamena.CHANGELOG[0][2][0] in text                 # la novità in italiano
    assert "{" not in text                                       # nessun segnaposto rimasto


def test_notes_since_an_older_version_list_every_version_between():
    older = pergamena.CHANGELOG[2][0]
    text = release_notes.notes(since=older)
    assert f"**{pergamena.CHANGELOG[0][0]}**" in text and f"**{pergamena.CHANGELOG[1][0]}**" in text
    assert f"**{older}**" not in text
