"""Le lingue: traduzioni complete, lingua del sistema, finestre che si aprono senza testi tagliati."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pergamena import i18n, squeeze
from pergamena.dialogs import PagesField
from pergamena.engine import parse_ranges
from tests.conftest import build_pdf

ROOT = Path(__file__).resolve().parent.parent
OTHERS = [code for code in i18n.LANGUAGES if code != i18n.SOURCE]


def test_every_language_is_complete():
    done = subprocess.run([sys.executable, str(ROOT / "packaging" / "lingue.py")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-2000:]


@pytest.fixture
def back_to_italian():
    yield
    i18n.use("it")


def test_texts_change_and_fall_back(back_to_italian):
    assert i18n.tr("Salva") == "Salva"
    for code, word in (("en", "Save"), ("fr", "Enregistrer"), ("de", "Speichern"), ("es", "Guardar"), ("pt", "Salvar")):
        i18n.use(code)
        assert i18n.tr("Salva") == word and i18n.language() == code
        assert i18n.tr("Un testo che non esiste") == "Un testo che non esiste"
    i18n.use("de")          # le novità delle versioni sono solo in inglese: il tedesco ripiega lì
    assert i18n.tr("Catena di fiducia") == "Vertrauenskette"
    assert i18n.tr("Pacchetti Linux anche per processori ARM a 64 bit").startswith("Linux packages")
    assert i18n.decimal("2.4") == "2,4"
    i18n.use("en")
    assert i18n.decimal("2.4") == "2.4" and squeeze.human(2_400_000) == "2.4 MB"
    i18n.use("xx")
    assert i18n.language() == "en"


def test_language_comes_from_setting_then_system(monkeypatch, tmp_path):
    monkeypatch.delenv("PERGAMENA_LANG", raising=False)
    for key in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(i18n, "system_language", lambda: "fr")
    assert i18n._choose() == "fr"
    from pergamena.paths import config_dir
    config_dir().mkdir(parents=True, exist_ok=True)
    (config_dir() / "pergamena.ini").write_text("[General]\nlanguage=de\n", encoding="utf-8")
    assert i18n._choose() == "de"
    monkeypatch.setenv("PERGAMENA_LANG", "es")
    assert i18n._choose() == "es"


def test_computer_defaults_count_until_the_user_chooses(monkeypatch):
    """I valori dell'amministratore (registro di Windows, scritti dall'MSI) cedono davanti a ogni scelta dell'utente."""
    from pergamena import machine
    from pergamena.paths import config_dir
    from pergamena.settings import DEFAULTS, Settings
    monkeypatch.delenv("PERGAMENA_LANG", raising=False)
    monkeypatch.setattr(i18n, "system_language", lambda: "fr")
    monkeypatch.setattr(machine, "defaults", lambda: {"language": "de", "verify_online": "0", "ui_scale": "125"})
    monkeypatch.setitem(DEFAULTS, "verify_online", True)
    settings = Settings()
    assert i18n._choose() == "de"
    assert settings.get("language") == "de" and settings.get("verify_online") is False
    assert settings.get("ui_scale") == 125
    settings.set("language", "")            # «Segui il sistema», scelto apposta
    settings.set("verify_online", True)
    settings.sync()
    assert (config_dir() / "pergamena.ini").exists()
    assert i18n._choose() == "fr"
    assert Settings().get("language") == "" and Settings().get("verify_online") is True
    monkeypatch.setattr(machine, "defaults", lambda: {"language": "xx"})
    settings.set("language", "it")
    settings.sync()
    assert i18n._choose() == "it"


def test_system_language_unknown_means_english(monkeypatch):
    from PySide6.QtCore import QLocale
    monkeypatch.setattr(i18n, "_mac_languages", lambda: [])       # su un Mac vero risponderebbero le sue preferenze
    for name, code in (("ja_JP", "en"), ("pt_BR", "pt"), ("de_AT", "de"), ("it_CH", "it")):
        monkeypatch.setattr(QLocale, "system", staticmethod(lambda name=name: QLocale(name)))
        for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
            monkeypatch.setenv(key, f"{name}.UTF-8")
        assert i18n.system_language() == code, name


def test_presets_survive_a_language_change(back_to_italian):
    i18n.use("de")
    assert i18n.source("E-Mail", squeeze._SOURCE) == "E-mail" and i18n.source("Mio", squeeze._SOURCE) == "Mio"
    assert squeeze.local("Bildschirm") == squeeze.BUILT_IN[0][0] and squeeze.local("Mio") == "Mio"


def test_pages_default_to_the_whole_document(app):
    field = PagesField(12)
    assert field.text() == "1-12" and parse_ranges(field.text(), 12) == list(range(12))
    assert (field.first.minimum(), field.first.value(), field.last.value(), field.last.maximum()) == (1, 1, 12, 12)
    field.first.setValue(4)
    field.last.setValue(2)          # «da» non supera mai «a»
    assert field.text() == "2-2"
    field.list.setText("1-3, 5, 8-")
    assert parse_ranges(field.text(), 12) == [0, 1, 2, 4, 7, 8, 9, 10, 11] and not field.first.isEnabled()
    field.list.setText("")
    assert field.first.isEnabled() and parse_ranges("", 12) == list(range(12))
    assert field.first.accessibleName() and field.last.accessibleName() and field.list.accessibleName()
    assert PagesField(9, "3-5").text() == "3-5" and PagesField(9, "1, 4").text() == "1, 4"


@pytest.mark.parametrize("code", OTHERS)
def test_window_in_every_language(code, tmp_path):
    """La finestra vera, in un processo a parte come all'avvio: nessun testo tagliato, nessun controllo senza nome."""
    sample = build_pdf(tmp_path / "campione.pdf")
    env = {**os.environ, "PERGAMENA_LANG": code, "QT_QPA_PLATFORM": "offscreen"}
    done = subprocess.run([sys.executable, "-m", "tests.lingua", str(sample), "100"], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=240)
    line = next((x for x in done.stdout.splitlines() if x.startswith("RAPPORTO")), None)
    assert line, done.stderr[-2000:]
    report = json.loads(line[8:])
    assert report["language"] == code and not report["errors"], report["errors"]
    assert len(report["dialogs"]) >= 19, report["dialogs"]
    assert not report["clipped"], report["clipped"]
    assert not report["unnamed"], report["unnamed"]
    assert report["title"] != "Impostazioni…"


def test_text_size_and_contrast_follow_the_system(app, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFont, QFontDatabase

    from pergamena.theme import theme
    usual = {"win32": 9.0, "darwin": 13.0 * 72 / 96}.get(sys.platform, 10.0)
    for points, wanted in ((usual, 100), (usual * 1.5, 150), (usual * 4, 200), (usual / 2, 100)):
        font = QFont("Sans Serif")
        font.setPointSizeF(points)
        monkeypatch.setattr(QFontDatabase, "systemFont", staticmethod(lambda _kind, font=font: font))
        assert theme.system_scale() == wanted, points
        theme.apply(app, "light", 0)
        assert theme.scale == wanted / 100
    theme.apply(app, "light", 130)
    assert theme.scale == 1.3
    hints = type(app.styleHints().accessibility())
    monkeypatch.setattr(hints, "contrastPreference", lambda _self: Qt.ContrastPreference.HighContrast)
    assert theme.resolve("system") == "contrast" and theme.resolve("light") == "light"
    theme.apply(app, "light", 100)


def test_mac_preferred_languages_come_first(monkeypatch):
    """Su macOS valgono le «Lingue preferite», lette dalle preferenze: prima quelle della sola app."""
    import subprocess
    answers = {i18n.__name__: None, "-g": '(\n    "it-IT",\n    "en-US"\n)\n'}

    def run(command, **_):
        text = answers.get(command[2])
        return subprocess.CompletedProcess(command, 0 if text else 1, stdout=text or "", stderr="")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert i18n.wanted()[:2] == ["it-IT", "en-US"] and i18n.system_language() == "it"
    answers["io.github.pergamena_pdf.Pergamena"] = '(\n    "de-DE"\n)\n'
    assert i18n.system_language() == "de"
    answers.update({"io.github.pergamena_pdf.Pergamena": None, "-g": '(\n    "ja-JP",\n    "pt-BR"\n)\n'})
    assert i18n.system_language() == "pt"
