#!/usr/bin/env bash
# Dispone i file come vanno nel sistema. Uso: tree.sh SORGENTI PROGRAMMA DESTINAZIONE
set -Eeuo pipefail
src=$1 app=$2 dest=$3
id=io.github.pergamena_pdf.Pergamena
install -d "$dest/opt" "$dest/usr/bin"
cp -a "$app" "$dest/opt/pergamena"
install -m755 "$src/packaging/launcher.sh" "$dest/usr/bin/pergamena"
install -Dm644 "$src/packaging/$id.desktop" "$dest/usr/share/applications/$id.desktop"
install -Dm644 "$src/packaging/$id.metainfo.xml" "$dest/usr/share/metainfo/$id.metainfo.xml"
install -Dm644 "$src/pergamena/assets/pergamena.svg" "$dest/usr/share/icons/hicolor/scalable/apps/$id.svg"
for f in LICENSE README.md THIRD-PARTY.md; do
  install -Dm644 "$src/$f" "$dest/usr/share/doc/pergamena/$f"
done
chmod -R u=rwX,go=rX "$dest"
chmod 755 "$dest/usr/bin/pergamena"
