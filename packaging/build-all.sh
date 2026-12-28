#!/usr/bin/env bash
# Crea tutti i pacchetti in dist/ per il processore su cui gira (x86_64 o aarch64). Servono docker, dpkg-deb e rpmbuild.
# DOCKER_ARGS aggiunge opzioni a docker run (per esempio per un proxy).
set -Eeuo pipefail
src=$(cd "$(dirname "$0")/.." && pwd)
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$src/pergamena/__init__.py")
out=$src/dist
rm -rf "$out"
mkdir -p "$out/app"
read -r -a extra <<< "${DOCKER_ARGS:-}"
docker run --rm "${extra[@]}" -v "$src:/src:ro" -v "$out/app:/out" ubuntu:24.04 bash /src/packaging/bundle.sh /src /out
"$src/packaging/deb.sh" "$src" "$out/app/pergamena" "$out" "$version" &
"$src/packaging/rpm.sh" "$src" "$out/app/pergamena" "$out" "$version" > "$out/rpm.log" 2>&1 &
wait %1
wait %2
"$src/packaging/tree.sh" "$src" "$out/app/pergamena" "$out/tree"
docker run --rm "${extra[@]}" -v "$src/packaging:/pkg:ro" -v "$out:/out" ubuntu:24.04 bash /pkg/arch.sh "$version"
rm -rf "$out/tree" "$out/rpm.log"
(cd "$out" && sha256sum ./*.deb ./*.rpm ./*.pkg.tar.zst > "SHA256SUMS-linux-$(uname -m)")
ls -lh "$out"
