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
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            // Il codice nativo di MuPDF cerca classi e metodi per nome: niente riduzione né nomi cambiati.
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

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
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
    }
}

dependencies {
    // MuPDF 1.27 (AGPL) ricompilato e pubblicato su Maven Central. L'originale di Artifex, con le stesse classi, è
    // com.artifex.mupdf:fitz su https://maven.ghostscript.com: per usarlo basta aggiungere quel deposito.
    implementation("net.timelegend.mupdf:fitz:1.27.1.13")
    implementation("org.bouncycastle:bcpkix-jdk18on:1.87")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.18.1")
}
