#!/usr/bin/env bash
# Crea il programma autonomo in OUT/pergamena. Va eseguito in ubuntu:24.04, così gira
# su ogni distribuzione con glibc 2.39 o successiva.
# Uso: bundle.sh SORGENTI OUT
set -Eeuo pipefail
src=$1 out=$2
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends python3 python3-venv libpython3.12 binutils \
  libegl1 libgl1 libopengl0 libglib2.0-0t64 libdbus-1-3 libfontconfig1 libcups2t64 \
  libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxcb-xfixes0 \
  libwayland-client0 libwayland-cursor0 libwayland-egl1
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install -q -r "$src/packaging/requirements.lock"
excludes=()
for m in pymupdf.layout pymupdf4llm pymupdf_layout onnxruntime networkx tkinter \
         PySide6.QtQml PySide6.QtQuick PySide6.QtMultimedia PySide6.QtWebEngineCore; do
  excludes+=(--exclude-module "$m")
done
"$work/venv/bin/pyinstaller" --noconfirm --clean --onedir --noupx --name pergamena \
  --paths "$src" --add-data "$src/pergamena/assets:pergamena/assets" \
  --hidden-import tesserocr --hidden-import pyjpegli --collect-all mozjpeg_lossless_optimization --collect-submodules zopfli --collect-submodules pyhanko --collect-data pyhanko --collect-data docx --collect-data tzdata "${excludes[@]}" \
  --distpath "$out" --workpath "$work/build" --specpath "$work" "$src/packaging/entry.py"

# parti che non usiamo: modelli di analisi della pagina, QML, tastiera virtuale, tema GTK
lib=$out/pergamena/_internal
rm -rf "$lib/pymupdf/layout" "$lib/pymupdf/mupdf-devel" "$lib/PySide6/Qt/qml"
rm -f "$lib"/PySide6/Qt/lib/libQt6{Quick,Qml,VirtualKeyboard}*.so.6
rm -f "$lib"/PySide6/Qt/plugins/platforminputcontexts/libqtvirtualkeyboard*.so
rm -f "$lib"/PySide6/Qt/plugins/platformthemes/libqgtk3.so
find "$lib/PySide6/Qt/translations" -name '*.qm' ! -name 'qt*_it.qm' ! -name 'qt*_en.qm' ! -name 'qt*_fr.qm' \
  ! -name 'qt*_de.qm' ! -name 'qt*_es.qm' ! -name 'qt*_pt*.qm' -delete
# librerie di base: quelle del sistema sono sempre almeno altrettanto recenti
rm -f "$lib"/libstdc++.so.6 "$lib"/libgcc_s.so.1

QT_QPA_PLATFORM=offscreen "$out/pergamena/pergamena" --selftest
