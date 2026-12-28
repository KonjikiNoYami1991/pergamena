#!/usr/bin/env bash
# Crea il pacchetto Arch da /out/tree dentro ubuntu:24.04, che offre makepkg e fakeroot.
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends makepkg pacman-package-manager fakeroot libarchive-tools zstd \
  binutils file
useradd -m builder
install -d -o builder /build
install -o builder -m644 /pkg/PKGBUILD /build/PKGBUILD
cd /build
su builder -c "PERGAMENA_VERSION=${1:?versione} PERGAMENA_TREE=/out/tree PKGEXT=.pkg.tar.zst CARCH=$(uname -m) makepkg --nodeps"
cp /build/*.pkg.tar.zst /out/
