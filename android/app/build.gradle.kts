plugins {
    // Dalla versione 9 il plugin di Android compila da sé anche Kotlin.
    id("com.android.application")
}

android {
    namespace = "io.github.pergamena_pdf.pergamena"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.pergamena_pdf.pergamena"
        minSdk = 26
        targetSdk = 36
        versionCode = 8
        versionName = "0.5.0"
        // Solo per le prove sull'emulatore: nell'app non entra nessuna libreria AndroidX.
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    // La chiave definitiva non sta nel deposito: arriva dall'ambiente (su GitHub, dai segreti). Senza, la versione «release» resta non firmata.
    val keystore = System.getenv("PERGAMENA_KEYSTORE")?.takeIf { it.isNotBlank() }?.let(::file)?.takeIf { it.isFile }
    signingConfigs {
        if (keystore != null) create("release") {
            storeFile = keystore
            storeType = "PKCS12"
            storePassword = System.getenv("PERGAMENA_KEYSTORE_PASSWORD")
            keyAlias = "pergamena"
            keyPassword = System.getenv("PERGAMENA_KEYSTORE_PASSWORD")
        }
    }

    buildTypes {
        release {
            if (keystore != null) signingConfig = signingConfigs.getByName("release")
            // Il codice nativo di MuPDF cerca classi e metodi per nome: niente riduzione né nomi cambiati.
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // I dati di Tesseract sono gli stessi della versione per computer: nel deposito stanno una volta sola.
    sourceSets["main"].assets.srcDirs("src/main/assets", "../../pergamena/assets/tessdata")
    // Le prove sull'emulatore usano gli stessi documenti di quelle sul computer.
    sourceSets["androidTest"].resources.srcDirs("src/test/resources")

    // Telefoni da un lato, processori diversi dall'altro: un APK per architettura pesa circa un quarto.
    splits {
        abi {
            isEnable = true
            reset()
            include("arm64-v8a", "armeabi-v7a", "x86_64")
            isUniversalApk = true
        }
    }

    packaging {
        resources.excludes += listOf("META-INF/versions/**", "META-INF/*.SF", "META-INF/*.RSA")
        // Le tre librerie di BouncyCastle portano lo stesso testo di licenza: ne resta una copia.
        resources.pickFirsts += listOf("META-INF/LICENSE.md", "META-INF/NOTICE.md")
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
        // Le prove cercano i comandi per nome, in italiano; quelle sulle lingue la cambiano da sole.
        unitTests.all {
            it.systemProperty("pergamena.lingua", "it")
            it.systemProperty("tsl", "src/main/assets/TSL-IT.xml")
            it.systemProperty("sorgenti", "src/main/kotlin")
            // Le schermate si disegnano davvero, per misurare contrasto e testi tagliati.
            it.systemProperty("robolectric.graphicsMode", "NATIVE")
            it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
            // MuPDF compilato per il computer (tools/mupdf-host.sh): senza, le prove che aprono PDF vengono saltate.
            (project.findProperty("mupdf") as String?)?.let { dir -> it.systemProperty("java.library.path", dir) }
            it.jvmArgs("--add-opens=java.base/java.lang=ALL-UNNAMED", "--add-opens=java.base/java.io=ALL-UNNAMED")
            it.maxHeapSize = "3g"
            it.setForkEvery(1)
            it.testLogging { events("failed", "skipped"); exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
        }
    }
}

dependencies {
    // MuPDF (AGPL) ricompilato e pubblicato su Maven Central. Il pacchetto si chiama 1.27, ma il codice nativo che contiene è 1.24.9:
    // i difetti di quella versione aggirati in Engine.kt sono descritti lì. L'originale di Artifex, con le stesse classi, è
    // com.artifex.mupdf:fitz su https://maven.ghostscript.com: per usarlo basta aggiungere quel deposito.
    implementation("net.timelegend.mupdf:fitz:1.27.1.13")
    implementation("org.bouncycastle:bcpkix-jdk18on:1.87")
    // Tesseract 5.5 (Apache 2.0) con Leptonica, solo per arm64-v8a. Le coroutine che si porta dietro qui non servono: si usa il livello sotto.
    implementation("dev.ffmpegkit-maintained:tesseract-android:5.5.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")

    androidTestImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.6.2")
}
