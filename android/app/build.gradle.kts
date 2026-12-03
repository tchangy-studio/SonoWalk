import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Clé de signature gardée hors du dépôt (sinon chaque version serait une autre appli pour Android)
val cle = rootProject.file("signature.properties")
val signature = Properties().apply { if (cle.exists()) cle.inputStream().use { load(it) } }

// La page SonoWalk (app/ et skins/ du dépôt) est livrée dans l'APK : l'appli marche sans serveur.
val pageWeb = layout.buildDirectory.dir("page-web")
val copierPage by tasks.registering(Sync::class) {
    into(pageWeb.map { it.dir("web") })
    from(rootProject.file("../app")) {
        exclude("android/**", "telecharger/**", "rapport-qualite.json", "sw.js", "manifest.webmanifest")
    }
    from(rootProject.file("../skins")) { into("skins") }
    from(rootProject.file("polices")) { into("polices") }
    from(rootProject.file("boutique")) { into("boutique") }
}

android {
    namespace = "studio.tchangy.sonowalk"
    compileSdk = 36
    defaultConfig {
        applicationId = "studio.tchangy.sonowalk"
        minSdk = 26
        targetSdk = 36
        versionCode = 2
        versionName = "0.2.0"
    }
    signingConfigs {
        if (cle.exists()) create("maison") {
            storeFile = rootProject.file(signature.getProperty("fichier"))
            storePassword = signature.getProperty("motdepasse")
            keyAlias = signature.getProperty("alias")
            keyPassword = signature.getProperty("motdepasse")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "regles.pro")
            if (cle.exists()) signingConfig = signingConfigs.getByName("maison")
        }
    }
    sourceSets["main"].assets.srcDir(pageWeb)
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    // pas de rapport de dépendances chiffré dans l'APK : rien qui ressemble à un traçage
    dependenciesInfo { includeInApk = false; includeInBundle = false }
}

tasks.named("preBuild") { dependsOn(copierPage) }

dependencies {
    val media3 = "1.5.1"
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-exoplayer-hls:$media3")
    implementation("androidx.media3:media3-session:$media3")
    implementation("androidx.media3:media3-datasource:$media3")
    implementation("androidx.media3:media3-database:$media3")
    implementation("com.android.billingclient:billing-ktx:7.1.1")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.fragment:fragment-ktx:1.8.5")   // (la boutique Google Play en tire une vieille version)
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.google.guava:guava:33.3.1-android")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-guava:1.9.0")
}
