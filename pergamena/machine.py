"""Valori iniziali decisi da chi amministra il computer (solo Windows).

Si leggono da HKLM\\Software\\Pergamena\\Defaults: il nome è quello di una preferenza in `settings.DEFAULTS`, il
dato un testo o un DWORD. Li scrive il pacchetto MSI, oppure un criterio di gruppo. Valgono finché l'utente non
sceglie da sé nelle impostazioni: non bloccano niente.
"""
from __future__ import annotations

import functools
import sys

KEY = r"Software\Pergamena\Defaults"


@functools.cache
def defaults() -> dict[str, str]:
    if sys.platform != "win32":
        return {}
    import winreg
    found: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            for n in range(winreg.QueryInfoKey(key)[1]):
                name, value, kind = winreg.EnumValue(key, n)
                if kind in (winreg.REG_SZ, winreg.REG_DWORD):
                    found[name.lower()] = str(value).strip()
    except OSError:
        pass            # nessun valore deciso dall'amministratore
    return found
