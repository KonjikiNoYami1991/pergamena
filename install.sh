#!/usr/bin/env bash
# Scarica e installa l'ultima versione di Pergamena da GitHub.
#   curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
# Per una versione precisa: ... | PERGAMENA_VERSION=0.2.0 bash
# Codici di uscita: 0 fatto, 1 sistema non adatto, 2 scaricamento o controllo falliti.
set -Eeuo pipefail

repo=${PERGAMENA_REPO:-https://github.com/KonjikiNoYami1991/pergamena}

die() {
  printf 'Errore: %s\n' "$2" >&2
  exit "$1"
}

fetch() {
  curl -fL --retry 3 --connect-timeout 20 --progress-bar -o "$2" "$1" || die 2 "non riesco a scaricare $1"
}

main() {
  local version family file glibc dir sudo=()
  command -v curl >/dev/null || die 1 "serve curl"
  [[ $(uname -m) == x86_64 ]] || die 1 "ci sono pacchetti solo per processori a 64 bit x86_64"
  glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | cut -d' ' -f2) || glibc=0
  [[ $(printf '2.39\n%s\n' "${glibc:-0}" | sort -V | head -n1) == 2.39 ]] ||
    die 1 "serve un sistema più recente (glibc 2.39): Debian 13, Ubuntu 24.04, Fedora 43, Arch o successivi"

  if command -v apt-get >/dev/null; then family=deb
  elif command -v dnf >/dev/null; then family=rpm
  elif command -v pacman >/dev/null; then family=arch
  else die 1 "non trovo apt, dnf o pacman: installa a mano da $repo/releases"; fi

  version=${PERGAMENA_VERSION:-}
  if [[ -z $version ]]; then
    version=$(curl -fsSLI --connect-timeout 20 -o /dev/null -w '%{url_effective}' "$repo/releases/latest") ||
      die 2 "non riesco a leggere le versioni disponibili"
    version=${version##*/v}
  fi
  [[ $version =~ ^[0-9]+(\.[0-9]+)+$ ]] || die 2 "nessuna versione pubblicata in $repo/releases"

  case $family in
    deb) file=pergamena_${version}_amd64.deb ;;
    rpm) file=pergamena-${version}-1.x86_64.rpm ;;
    arch) file=pergamena-${version}-1-x86_64.pkg.tar.zst ;;
  esac
  dir=$(mktemp -d)
  # shellcheck disable=SC2064  # il percorso va fissato adesso
  trap "rm -rf '$dir'" EXIT
  chmod 755 "$dir"            # apt legge il pacchetto con un utente senza privilegi
  printf 'Scarico Pergamena %s (%s)\n' "$version" "$file"
  fetch "$repo/releases/download/v$version/$file" "$dir/$file"
  fetch "$repo/releases/download/v$version/SHA256SUMS" "$dir/SHA256SUMS"
  (cd "$dir" && grep -F "$file" SHA256SUMS | sha256sum -c --status) || die 2 "il file scaricato è rovinato: riprova"

  if ((EUID != 0)); then
    command -v sudo >/dev/null || die 1 "serve sudo, oppure lancia questo script come root"
    sudo=(sudo)
  fi
  # da «curl | bash» lo standard input è lo script: le domande vanno al terminale
  local tty=/dev/null yes=(-y) yes_arch=(--noconfirm)
  if { : </dev/tty; } 2>/dev/null; then tty=/dev/tty yes=() yes_arch=(); fi
  case $family in
    deb) "${sudo[@]}" apt-get update && "${sudo[@]}" apt-get install "${yes[@]}" "$dir/$file" ;;
    rpm) "${sudo[@]}" dnf install "${yes[@]}" "$dir/$file" ;;
    arch) "${sudo[@]}" pacman -U "${yes_arch[@]}" "$dir/$file" ;;
  esac <"$tty"
  printf '\nFatto. Trovi Pergamena nel menu delle applicazioni, oppure scrivi: pergamena\n'
}

main "$@"
