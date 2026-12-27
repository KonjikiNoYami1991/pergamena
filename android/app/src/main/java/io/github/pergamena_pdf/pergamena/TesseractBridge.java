package io.github.pergamena_pdf.pergamena;

import dev.ffmpegkit.tesseract.TesseractJNI;

/** Kotlin non può usare questa classe, che la libreria dichiara interna; da Java si può, ed evita le coroutine. */
final class TesseractBridge implements AutoCloseable {
    private final long handle;

    TesseractBridge(String data, String languages) {
        handle = TesseractJNI.INSTANCE.nativeInit(data, languages, 1);
        if (handle == 0) throw new IllegalStateException("Il riconoscimento del testo non parte su questo dispositivo");
        TesseractJNI.INSTANCE.nativeSetPageSegMode(handle, 3);
    }

    /** Un punto per byte, in grigio. Restituisce un elenco JSON di parole con posizione e affidabilità. */
    String words(byte[] gray, int width, int height) {
        TesseractJNI.INSTANCE.nativeSetImage(handle, gray, width, height, 1, width);
        // È questa chiamata che fa partire il riconoscimento.
        TesseractJNI.INSTANCE.nativeGetUTF8Text(handle);
        return TesseractJNI.INSTANCE.nativeGetWords(handle);
    }

    @Override
    public void close() {
        TesseractJNI.INSTANCE.nativeEnd(handle);
    }
}
