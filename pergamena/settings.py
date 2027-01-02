"""Preferenze dell'utente (file INI in ~/.config/pergamena)."""
from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal

from . import machine
from .paths import config_dir

DEFAULTS: dict[str, Any] = {
    "language": "", "theme": "system", "page_colors": "original", "ui_scale": 0,
    "restore_position": True, "author": "",
    "reader_font": "Atkinson Hyperlegible Next", "reader_size": 18, "reader_spacing": 160,
    "speech_rate": 0, "speech_lang": "auto", "ocr_langs": "ita+eng", "convert_kind": "docx", "convert_style": "auto",
    "convert_a4": False,
    "annot_color": "#ffd43b", "text_size": 12, "ruler": False, "side_panel": True,
    "verify_online": True, "compress_suffix": None, "compress_place": "same", "compress_keep": "skip",
    "compress_params": False, "watch_on": False, "watch_folder": "", "watch_preset": "E-mail",
    "reopen_session": False, "measure_ratio": "1", "measure_unit": "cm", "tsa_url": "",
    "tsa_user": "", "sign_format": "pdf",
}


class Settings(QObject):
    changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._q = QSettings(str(config_dir() / "pergamena.ini"), QSettings.Format.IniFormat)

    def get(self, key: str) -> Any:
        default = DEFAULTS[key]
        value = self._q.value(key)
        if value is None:           # l'utente non ha scelto: vale il computer, poi il programma
            value = machine.defaults().get(key, default)
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).lower() in ("true", "1")
        if isinstance(default, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default
        return value if isinstance(value, str) else default

    def set(self, key: str, value: Any) -> None:
        if self.get(key) != value:
            self._q.setValue(key, value)
            self.changed.emit(key)

    def _json(self, key: str, default: Any) -> Any:
        try:
            value = json.loads(self._q.value(key, "") or "null")
        except (TypeError, ValueError):
            return default
        return value if isinstance(value, type(default)) else default

    # --- file recenti e posizione di lettura
    def recents(self) -> list[str]:
        return [p for p in self._json("recents", []) if isinstance(p, str)]

    def add_recent(self, path: str) -> None:
        items = [path] + [p for p in self.recents() if p != path]
        self._q.setValue("recents", json.dumps(items[:12]))
        self.changed.emit("recents")

    def remove_recent(self, path: str) -> None:
        self._q.setValue("recents", json.dumps([p for p in self.recents() if p != path]))
        self.changed.emit("recents")

    def clear_recents(self) -> None:
        self._q.setValue("recents", "[]")
        self._q.setValue("positions", "{}")
        self._q.setValue("session", "[]")
        self.changed.emit("recents")

    def position(self, path: str) -> int:
        page = self._json("positions", {}).get(path, 0)
        return page if isinstance(page, int) else 0

    def set_position(self, path: str, page: int) -> None:
        data = self._json("positions", {})
        data.pop(path, None)
        data[path] = page
        while len(data) > 100:
            data.pop(next(iter(data)))
        self._q.setValue("positions", json.dumps(data))

    # --- documenti aperti alla chiusura
    def session(self) -> list[str]:
        return [p for p in self._json("session", []) if isinstance(p, str)]

    def set_session(self, paths: list[str]) -> None:
        self._q.setValue("session", json.dumps(paths))

    # --- firme a mano che l'utente ha chiesto di ricordare
    def seal(self, what: str) -> dict:
        data = self._json("seals", {}).get(what)
        return data if isinstance(data, dict) else {}

    def set_seal(self, what: str, data: dict | None) -> None:
        seals = self._json("seals", {})
        seals.pop(what, None)
        if data:
            seals[what] = data
        self._q.setValue("seals", json.dumps(seals))

    # --- certificati di CA scelti dall'utente per verificare le firme
    def trusted_certs(self) -> list[str]:
        return [p for p in self._json("trusted_certs", []) if isinstance(p, str)]

    def set_trusted_certs(self, paths: list[str]) -> None:
        self._q.setValue("trusted_certs", json.dumps(paths))

    def sync(self) -> None:
        self._q.sync()
