plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "ru.jarvis.app"
    compileSdk = 34

    defaultConfig {
        applicationId = "ru.jarvis.app"
        minSdk = 23
        targetSdk = 34
        versionCode = 4
        versionName = "0.4"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }

    compileOptions {
        isCoreLibraryDesugaringEnabled = true   // java.util.Optional и др. для Android 6 (нужны ONNX Runtime)
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    androidResources {
        noCompress += listOf("onnx")
    }
}

dependencies {
    // GigaAM v3 (те же ONNX-файлы, что и у Джарвиса на ПК через onnx-asr)
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.17.3")
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.0.4")
}
