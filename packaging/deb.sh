#!/usr/bin/env bash
# Uso: deb.sh SORGENTI PROGRAMMA OUT VERSIONE
set -Eeuo pipefail
src=$1 app=$2 out=$3 version=$4
case $(uname -m) in
  x86_64) arch=amd64 ;;
  aarch64) arch=arm64 ;;
  *) echo "processore non previsto: $(uname -m)" >&2; exit 1 ;;
esac
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
"$src/packaging/tree.sh" "$src" "$app" "$root"
install -d "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CTRL
Package: pergamena
Version: $version
Section: text
Priority: optional
Architecture: $arch
Maintainer: Progetto Pergamena <pergamena@example.invalid>
Installed-Size: $(du -sk "$root/opt" | cut -f1)
Depends: libc6 (>= 2.39), libstdc++6, libegl1, libgl1, libopengl0, libfontconfig1, fontconfig, libdbus-1-3
Recommends: speech-dispatcher, speech-dispatcher-espeak-ng, fonts-liberation, xdg-desktop-portal, ghostscript
Suggests: libreoffice
Description: Lettore ed editor PDF accessibile
 Legge, annota, modifica, converte, confronta e firma i PDF. Riconosce il testo delle
 scansioni e lo legge ad alta voce. Senza pubblicita e senza account.
CTRL
dpkg-deb --root-owner-group -Zxz --build "$root" "$out/pergamena_${version}_${arch}.deb"
