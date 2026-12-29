#!/bin/bash
# Compila MuPDF 1.24.9 per il computer, la stessa versione del codice nativo dentro l'app: serve alle prove, che altrimenti saltano
# tutto ciò che apre un PDF. Uso: tools/mupdf-host.sh <cartella>; poi ./gradlew testDebugUnitTest -Pmupdf=<cartella>/build/java/release
set -euo pipefail
dir=${1:?cartella di destinazione}
commit=b605215666105cb401648a4fac507d2c2c895dea   # tag 1.24.9
if [ ! -f "$dir/build/java/release/libmupdf_java64.so" ]; then
    rm -rf "$dir"
    git init -q "$dir"
    git -C "$dir" remote add origin https://github.com/ArtifexSoftware/mupdf
    git -C "$dir" fetch -q --depth 1 origin "$commit"
    git -C "$dir" checkout -q FETCH_HEAD
    for m in curl freeglut tesseract leptonica; do git -C "$dir" config "submodule.thirdparty/$m.update" none; done
    git -C "$dir" submodule update -q --init --depth 1
    # Il Makefile chiede Java 7, che i compilatori di oggi non accettano più; FreeType, zlib e libcrypto sono quelli del sistema.
    make -C "$dir/platform/java" -j"$(nproc)" build=release JAVAC_FLAGS="-source 8 -target 8 -nowarn" ../../build/java/release/libmupdf_java64.so
fi
ls -l "$dir/build/java/release/libmupdf_java64.so"
