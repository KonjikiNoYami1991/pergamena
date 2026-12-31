#!/usr/bin/env bash
# Installa Pergamena: su Linux il pacchetto dell'ultima versione pubblicata su GitHub,
# su macOS crea Pergamena.app dai sorgenti (quelli accanto allo script, altrimenti main).
#   curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
# Per una versione precisa: ... | PERGAMENA_VERSION=0.2.0 bash
# Per togliere Pergamena: ... | bash -s -- --uninstall (su macOS si può anche trascinare l'app nel Cestino).
# Codici di uscita: 0 fatto, 1 sistema non adatto, 2 scaricamento o controllo falliti.
set -Eeuo pipefail

dir=
repo=${PERGAMENA_REPO:-https://github.com/KonjikiNoYami1991/pergamena}

die() {
  printf 'Errore: %s\n' "$2" >&2
  exit "$1"
}

fetch() {
  curl -fL --retry 3 --connect-timeout 20 --progress-bar -o "$2" "$1" || die 2 "non riesco a scaricare $1"
}

# Compatibile con bash 3.2, quella di macOS. uv, Python e librerie stanno in una cartella
# temporanea: alla fine resta solo l'app.
mac() {
  local here app=Pergamena.app target=/Applications src system
  [[ -w $target ]] || target=$HOME/Applications
  if pgrep -qf "/$app/Contents/MacOS/pergamena"; then die 1 "Pergamena è aperta: chiudila e riprova"; fi
  if [[ ${1:-} == --uninstall ]]; then
    rm -rf "/Applications/$app" "$HOME/Applications/$app"
    rm -f "$HOME/Library/PDF Services/Apri in Pergamena"
    printf 'Pergamena rimossa. Le preferenze restano in ~/Library/Application Support/Pergamena\n'
    return
  fi
  system=$(sw_vers -productVersion)
  ((${system%%.*} >= 14)) || die 1 "serve macOS 14 o successivo, qui c'è $system"
  if ((${system%%.*} < 15)) && ! command -v tesseract >/dev/null; then
    # il Tesseract incluso richiede macOS 15
    if command -v brew >/dev/null; then
      printf 'Installo Tesseract con Homebrew, per riconoscere il testo delle scansioni\n'
      brew install --quiet tesseract tesseract-lang || printf 'Tesseract non installato: il resto funziona lo stesso\n' >&2
    else
      printf 'Su macOS %s il riconoscimento del testo richiede Tesseract: brew install tesseract tesseract-lang\n' "$system"
    fi
  fi
  xcode-select -p >/dev/null 2>&1 ||
    die 1 "servono gli strumenti a riga di comando di Apple. Installali con: xcode-select --install"

  dir=$(mktemp -d)
  trap 'rm -rf "$dir"' EXIT
  here=$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd) || here=
  if [[ -n ${BASH_SOURCE[0]:-} && -f $here/packaging/macos.spec ]]; then
    src=$here
  else
    printf 'Scarico i sorgenti da GitHub\n'
    fetch "$repo/archive/refs/heads/main.tar.gz" "$dir/main.tar.gz"
    tar -xzf "$dir/main.tar.gz" -C "$dir"
    src=$dir/pergamena-main
  fi

  export UV_PYTHON_INSTALL_DIR=$dir/python UV_CACHE_DIR=$dir/cache UV_PYTHON_PREFERENCE=only-managed
  printf 'Scarico uv, Python e le librerie (circa 250 MB)\n'
  fetch https://astral.sh/uv/install.sh "$dir/uv.sh"
  UV_UNMANAGED_INSTALL=$dir/uv sh "$dir/uv.sh" >/dev/null 2>&1 || die 2 "non riesco a installare uv"
  "$dir/uv/uv" venv --quiet --python 3.13 "$dir/venv" || die 2 "non riesco a scaricare Python"
  "$dir/uv/uv" pip install --quiet --python "$dir/venv/bin/python" --constraints "$src/packaging/requirements.lock" \
    --overrides "$src/packaging/overrides.txt" "$src" pyinstaller || die 2 "non riesco a scaricare le librerie"

  printf 'Creo %s: servono un paio di minuti\n' "$app"
  mkdir "$dir/dist"
  "$dir/venv/bin/python" "$src/packaging/icona.py" "$dir/dist/pergamena.icns"
  if ! "$dir/venv/bin/pyinstaller" --noconfirm --log-level WARN --distpath "$dir/dist" --workpath "$dir/build" \
    "$src/packaging/macos.spec" >"$dir/log" 2>&1; then
    tail -n 30 "$dir/log" >&2
    die 1 "la creazione dell'app non è riuscita"
  fi
  "$dir/dist/$app/Contents/MacOS/pergamena" --selftest || die 1 "l'app creata non supera il controllo"

  mkdir -p "$target"
  rm -rf "${target:?}/$app"
  ditto "$dir/dist/$app" "$target/$app"
  # la voce «Apri in Pergamena» nel menu PDF di ogni finestra di stampa: nessun driver, basta un collegamento
  mkdir -p "$HOME/Library/PDF Services"
  ln -sfn "$target/$app" "$HOME/Library/PDF Services/Apri in Pergamena"
  printf '\nFatto: %s. La trovi anche nel Launchpad.\n' "$target/$app"
}

main() {
  command -v curl >/dev/null || die 1 "serve curl"
  if [[ $(uname -s) == Darwin ]]; then
    mac "$@"
    return
  fi
  local version family file glibc sudo=()
  local machine deb_arch
  machine=$(uname -m)
  case $machine in
    x86_64) deb_arch=amd64 ;;
    aarch64) deb_arch=arm64 ;;
    *) die 1 "ci sono pacchetti solo per processori a 64 bit: x86_64 (Intel, AMD) e aarch64 (ARM). Qui c'è $machine" ;;
  esac
  glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null | cut -d' ' -f2) || glibc=0
  [[ $(printf '2.39\n%s\n' "${glibc:-0}" | sort -V | head -n1) == 2.39 ]] ||
    die 1 "serve un sistema più recente (glibc 2.39): Debian 13, Ubuntu 24.04, Fedora 43, Arch o successivi"

  if command -v apt-get >/dev/null; then family=deb
  elif command -v dnf >/dev/null; then family=rpm
  elif command -v pacman >/dev/null; then family=arch
  else die 1 "non trovo apt, dnf o pacman: installa a mano da $repo/releases"; fi

  if ((EUID != 0)); then
    command -v sudo >/dev/null || die 1 "serve sudo, oppure lancia questo script come root"
    sudo=(sudo)
  fi
  # da «curl | bash» lo standard input è lo script: le domande vanno al terminale
  local tty=/dev/null yes=(-y) yes_arch=(--noconfirm)
  if { : </dev/tty; } 2>/dev/null; then tty=/dev/tty yes=() yes_arch=(); fi
  if [[ ${1:-} == --uninstall ]]; then
    case $family in
      deb) "${sudo[@]}" apt-get remove "${yes[@]}" pergamena ;;
      rpm) "${sudo[@]}" dnf remove "${yes[@]}" pergamena ;;
      arch) "${sudo[@]}" pacman -R "${yes_arch[@]}" pergamena ;;
    esac <"$tty"
    printf 'Pergamena rimossa. Le preferenze restano in ~/.config/pergamena\n'
    return
  fi

  version=${PERGAMENA_VERSION:-}
  if [[ -z $version ]]; then
    version=$(curl -fsSLI --connect-timeout 20 -o /dev/null -w '%{url_effective}' "$repo/releases/latest") ||
      die 2 "non riesco a leggere le versioni disponibili"
    version=${version##*/v}
  fi
  [[ $version =~ ^[0-9]+(\.[0-9]+)+$ ]] || die 2 "nessuna versione pubblicata in $repo/releases"

  case $family in
    deb) file=pergamena_${version}_${deb_arch}.deb ;;
    rpm) file=pergamena-${version}-1.${machine}.rpm ;;
    arch) file=pergamena-${version}-1-${machine}.pkg.tar.zst ;;
  esac
  dir=$(mktemp -d)
  trap 'rm -rf "$dir"' EXIT
  chmod 755 "$dir"            # apt legge il pacchetto con un utente senza privilegi
  printf 'Scarico Pergamena %s (%s)\n' "$version" "$file"
  fetch "$repo/releases/download/v$version/$file" "$dir/$file"
  fetch "$repo/releases/download/v$version/SHA256SUMS" "$dir/SHA256SUMS"
  (cd "$dir" && grep -F "$file" SHA256SUMS | sha256sum -c --status) || die 2 "il file scaricato è rovinato: riprova"

  case $family in
    deb) "${sudo[@]}" apt-get update && "${sudo[@]}" apt-get install "${yes[@]}" "$dir/$file" ;;
    rpm) "${sudo[@]}" dnf install "${yes[@]}" "$dir/$file" ;;
    arch) "${sudo[@]}" pacman -U "${yes_arch[@]}" "$dir/$file" ;;
  esac <"$tty"
  printf '\nFatto. Trovi Pergamena nel menu delle applicazioni, oppure scrivi: pergamena\n'
}

main "$@"
