#!/usr/bin/env bash
# Uso: rpm.sh SORGENTI PROGRAMMA OUT VERSIONE
set -Eeuo pipefail
src=$1 app=$2 out=$3 version=$4
top=$(mktemp -d)
trap 'rm -rf "$top"' EXIT
"$src/packaging/tree.sh" "$src" "$app" "$top/tree"
cat > "$top/pergamena.spec" <<SPEC
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
%define _binary_payload w19.zstdio
Name: pergamena
Version: $version
Release: 1
Summary: Lettore ed editor PDF accessibile
License: AGPL-3.0-or-later
BuildArch: x86_64
AutoReqProv: no
Requires: glibc >= 2.39
Requires: libEGL.so.1()(64bit)
Requires: libGL.so.1()(64bit)
Requires: libOpenGL.so.0()(64bit)
Requires: libstdc++
Requires: fontconfig
Requires: dbus-libs
Recommends: tesseract
Recommends: tesseract-langpack-ita
Recommends: speech-dispatcher
Recommends: speech-dispatcher-utils
Recommends: xdg-desktop-portal
Recommends: ghostscript
Suggests: libreoffice
%description
Legge, annota, modifica, firma e protegge i PDF. Riconosce il testo delle
scansioni e lo legge ad alta voce. Senza pubblicità e senza account.
%install
cp -a $top/tree/. %{buildroot}/
%files
/opt/pergamena
/usr/bin/pergamena
/usr/share/applications/*
/usr/share/metainfo/*
/usr/share/icons/hicolor/scalable/apps/*
%doc /usr/share/doc/pergamena
SPEC
rpmbuild -bb --define "_topdir $top/rpm" --define "_rpmdir $out" --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" "$top/pergamena.spec"
