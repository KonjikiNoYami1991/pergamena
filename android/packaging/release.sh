#!/bin/bash
# Costruisce gli APK «release» firmati con la chiave indicata e li controlla. Uso:
#   PERGAMENA_KEYSTORE=/percorso/pergamena-android.p12 PERGAMENA_KEYSTORE_PASSWORD=... packaging/release.sh <cartella di uscita>
# La chiave e la password non si scrivono mai nel deposito né nei registri: arrivano solo dall'ambiente.
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:?cartella di uscita}
: "${PERGAMENA_KEYSTORE:?manca PERGAMENA_KEYSTORE}" "${PERGAMENA_KEYSTORE_PASSWORD:?manca PERGAMENA_KEYSTORE_PASSWORD}"
export PERGAMENA_KEYSTORE PERGAMENA_KEYSTORE_PASSWORD
# La chiave deve aprirsi con quella password e contenere la voce «pergamena»: meglio saperlo subito, con parole chiare.
if ! owner=$(keytool -list -v -keystore "$PERGAMENA_KEYSTORE" -storetype PKCS12 -storepass:env PERGAMENA_KEYSTORE_PASSWORD -alias pergamena 2>/dev/null | sed -n 's/^Owner: //p'); then
    echo "La chiave non si apre: la password non corrisponde, il file non è un PKCS12 oppure manca la voce «pergamena»." >&2
    exit 1
fi
echo "Chiave di firma: $owner"
version=$(sed -n 's/^ *versionName = "\(.*\)"/\1/p' app/build.gradle.kts)
./gradlew --no-daemon assembleRelease
tools=$(ls -d "${ANDROID_HOME:?manca ANDROID_HOME}"/build-tools/* | sort -V | tail -1)
mkdir -p "$out"
for abi in arm64-v8a universal; do
    apk=app/build/outputs/apk/release/app-$abi-release.apk
    name=pergamena-android-$version-${abi/arm64-v8a/arm64}.apk
    "$tools/apksigner" verify --min-sdk-version 26 --print-certs "$apk" | grep -E "^Signer #1 certificate (DN|SHA-256)"
    # Una versione pubblicata non deve essere di prova: niente «debuggable».
    if "$tools/aapt2" dump badging "$apk" | grep -q application-debuggable; then echo "$apk è una versione di prova" >&2; exit 1; fi
    cp "$apk" "$out/$name"
done
(cd "$out" && sha256sum pergamena-android-*.apk > SHA256SUMS-android.txt && cat SHA256SUMS-android.txt)
