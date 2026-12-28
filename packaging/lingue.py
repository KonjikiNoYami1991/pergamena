#!/usr/bin/env python3
"""Tiene in ordine le traduzioni di Pergamena.

    python packaging/lingue.py            controlla che ogni lingua abbia tutti i testi e nessuno in più
    python packaging/lingue.py --testi    stampa i testi da tradurre, uno per riga, in JSON

I testi sono quelli passati a tr() nel codice: l'italiano è la chiave. Ogni lingua ha un file in
pergamena/assets/lang/<codice>.json. Per aggiungere una lingua: copia en.json, traduci i valori e aggiungi il
codice a LANGUAGES in pergamena/i18n.py.
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "pergamena" / "assets" / "lang"
FIELDS = re.compile(r"\{(\w*)[^}]*\}")
# testi che il motore delle firme traduce senza scriverli dentro T("…")
ENGINE_NAMES = ("Controfirma", "Marca temporale del documento", "Busta P7M")


def texts() -> dict[str, list[str]]:
    """Ogni testo passato a tr(), con i punti del codice in cui compare."""
    found: dict[str, list[str]] = {}
    for path in sorted((ROOT / "pergamena").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    found.setdefault(arg.value, []).append(f"{path.name}:{node.lineno}")
        if path.name == "motore_firme.py":      # il motore delle firme ha la sua funzione T(), che passa da tr()
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "T" and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        found.setdefault(arg.value, []).append(f"{path.name}:{node.lineno}")
            for text in ENGINE_NAMES:
                found.setdefault(text, []).append(f"{path.name}:0")
        if path.name == "__init__.py":      # le novità delle versioni: tradotte quando si mostrano
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CHANGELOG":
                    for item in ast.walk(node.value):
                        if isinstance(item, ast.Constant) and not item.value[:1].isdigit():
                            found.setdefault(item.value, []).append(f"{path.name}:{item.lineno}")
    return found


def problems(code: str, wanted: dict[str, list[str]], optional: set[str]) -> list[str]:
    try:
        table = json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"{code}: file illeggibile ({e})"]
    out = [f"{code}: manca «{t[:60]}» ({wanted[t][0]})" for t in wanted if t not in table and t not in optional]
    out += [f"{code}: in più «{t[:60]}»" for t in table if t not in wanted]
    for text, made in table.items():
        if text in wanted and sorted(set(FIELDS.findall(text))) != sorted(set(FIELDS.findall(made))):
            out.append(f"{code}: segnaposto diversi in «{text[:60]}»")
        if text in wanted and (text[:1].isspace(), text[-1:].isspace()) != (made[:1].isspace(), made[-1:].isspace()):
            out.append(f"{code}: spazi diversi ai bordi di «{text[:60]}»")
    return out


def main() -> int:
    wanted = texts()
    if "--testi" in sys.argv:
        json.dump(sorted(wanted), sys.stdout, ensure_ascii=False, indent=0)
        return 0
    sys.path.insert(0, str(ROOT))
    from pergamena import i18n
    english = json.loads((FOLDER / "en.json").read_text(encoding="utf-8")) if (FOLDER / "en.json").exists() else {}
    bad: list[str] = []
    for code in i18n.LANGUAGES:
        if code != i18n.SOURCE:
            bad += problems(code, wanted, set() if code == i18n.FALLBACK else set(english) & i18n_long(wanted))
    print("\n".join(bad[:60]) or f"Traduzioni in ordine: {len(wanted)} testi, {len(i18n.LANGUAGES)} lingue.")
    return 1 if bad else 0


def i18n_long(wanted: dict[str, list[str]]) -> set[str]:
    """Le novità delle versioni e i dettagli della verifica delle firme: le altre lingue ripiegano sull'inglese."""
    return {t for t, where in wanted.items() if all(w.startswith(("__init__.py", "motore_firme.py")) for w in where)}


if __name__ == "__main__":
    raise SystemExit(main())
