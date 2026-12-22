import java.util.Properties
import java.util.Base64
import java.security.SecureRandom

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

// Skins de la boutique : leurs sources sont dans un dépôt privé à part (jamais dans ce dépôt, qui sera public).
// Ils entrent dans l'APK chiffrés (AES-GCM, une clé par skin dérivée de la clé de l'appli, android/boutique.properties
// hors dépôt) ; seul l'aperçu reste lisible pour la vitrine. Sans dépôt privé : boutique vide.
val boutiqueSources = file(System.getenv("SONOWALK_BOUTIQUE") ?: rootProject.file("../../sonowalk-boutique").path)
val boutiqueCle = rootProject.file("boutique.properties")
val cleBoutique: String = Properties().apply { if (boutiqueCle.exists()) boutiqueCle.inputStream().use { load(it) } }.getProperty("cle", "")
val boutiqueChiffree = layout.buildDirectory.dir("boutique-chiffree")
val chiffrerBoutique by tasks.registering {
    if (boutiqueSources.isDirectory) inputs.dir(boutiqueSources)
    inputs.property("sources", boutiqueSources.path)
    inputs.property("cle", cleBoutique.hashCode())
    outputs.dir(boutiqueChiffree)
    doLast {
        val sortie = boutiqueChiffree.get().asFile
        sortie.deleteRecursively()
        if (!boutiqueSources.isDirectory || cleBoutique.isEmpty()) return@doLast
        val m = Base64.getDecoder().decode(cleBoutique)
        val sel = "studio.tchangy.sonowalk".toByteArray()
        val app = ByteArray(m.size) { (m[it].toInt() xor sel[it % sel.size].toInt()).toByte() }
        boutiqueSources.listFiles()?.filter { it.isDirectory && !it.name.startsWith(".") }?.forEach { skin ->
            val id = skin.name
            val mac = javax.crypto.Mac.getInstance("HmacSHA256").apply { init(javax.crypto.spec.SecretKeySpec(app, "HmacSHA256")) }
            val cle = javax.crypto.spec.SecretKeySpec(mac.doFinal("skin|$id".toByteArray()), "AES")
            skin.walkTopDown().filter { it.isFile && !it.name.startsWith(".") }.forEach { f ->
                val rel = f.relativeTo(skin).invariantSeparatorsPath
                val cible = File(sortie, "web/boutique/$id/$rel")
                cible.parentFile.mkdirs()
                if (rel.startsWith("apercu")) { f.copyTo(cible, true); return@forEach }
                val nonce = ByteArray(12).also { SecureRandom().nextBytes(it) }
                val c = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
                c.init(javax.crypto.Cipher.ENCRYPT_MODE, cle, javax.crypto.spec.GCMParameterSpec(128, nonce))
                c.updateAAD("$id/$rel".toByteArray())
                File(cible.path + ".enc").writeBytes(nonce + c.doFinal(f.readBytes()))
            }
        }
    }
}

android {
    namespace = "studio.tchangy.sonowalk"
    compileSdk = 36
    defaultConfig {
        manifestPlaceholders["nomAppli"] = "SonoWalk"
        applicationId = "studio.tchangy.sonowalk"
        minSdk = 26
        targetSdk = 36
        versionCode = 23
        buildConfigField("String", "CLE_BOUTIQUE", "\"$cleBoutique\"")
        versionName = "0.3.7"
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
        // version d'essai (18/12) : s'installe à côté de celle du Play Store, pour tester avant d'envoyer
        create("essai") {
            initWith(getByName("release"))
            applicationIdSuffix = ".essai"
            versionNameSuffix = "-essai"
            manifestPlaceholders["nomAppli"] = "SonoWalk essai"
            matchingFallbacks += listOf("release")
        }
    }
    sourceSets["main"].assets.srcDir(pageWeb)
    sourceSets["main"].assets.srcDir(boutiqueChiffree)
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    testOptions { unitTests { isIncludeAndroidResources = true } }
    // pas de rapport de dépendances chiffré dans l'APK : rien qui ressemble à un traçage
    dependenciesInfo { includeInApk = false; includeInBundle = false }
}

tasks.named("preBuild") { dependsOn(copierPage, chiffrerBoutique) }

dependencies {
    val media3 = "1.5.1"
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-exoplayer-hls:$media3")
    implementation("androidx.media3:media3-session:$media3")
    implementation("androidx.media3:media3-datasource:$media3")
    implementation("androidx.media3:media3-database:$media3")
    implementation("com.android.billingclient:billing-ktx:8.0.0")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.fragment:fragment-ktx:1.8.5")   // (la boutique Google Play en tire une vieille version)
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.google.guava:guava:33.3.1-android")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-guava:1.9.0")
    // essais sur l'ordinateur, sans téléphone (rien de tout ça n'entre dans l'APK)
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.test:core:1.6.1")
}
