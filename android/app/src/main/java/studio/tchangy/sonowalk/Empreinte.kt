package studio.tchangy.sonowalk

import android.content.Context
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Base64
import kotlinx.coroutines.suspendCancellableCoroutine
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlin.coroutines.resume

/**
 * Ouvrir un profil adulte avec l'empreinte (ou le visage) du téléphone.
 *
 * Le code à 4 chiffres du profil est gardé dans le téléphone, chiffré par une clé de l'Android Keystore qui ne
 * s'utilise qu'après une empreinte reconnue (BIOMETRIC_STRONG) et qui disparaît si on ajoute une empreinte au téléphone.
 * Le code est ensuite envoyé au serveur comme si on l'avait tapé : rien ne change côté serveur, et le code reste
 * valable partout. Une entrée par serveur et par profil. Android 11 et plus.
 */
class Empreinte(private val a: MainActivity) {
    private val prefs = a.getSharedPreferences("empreinte", Context.MODE_PRIVATE)
    private val alias = "sonowalk-empreinte"

    private fun cleDe(pid: String) = "${a.relais.serveur}|$pid"

    fun dispo(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return false
        val bm = a.getSystemService(BiometricManager::class.java) ?: return false
        return bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS
    }

    private fun cle(creer: Boolean): SecretKey? {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        if (!creer) return null
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        val spec = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setUserAuthenticationRequired(true)
            .setInvalidatedByBiometricEnrollment(true)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) spec.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
        g.init(spec.build())
        return g.generateKey()
    }

    private fun toutOublier() {
        prefs.edit().clear().apply()
        runCatching { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(alias) }
    }

    /** Fenêtre d'empreinte d'Android ; null si annulée (« Code ») ou en échec. */
    private suspend fun demander(c: Cipher, titre: String): Cipher? = suspendCancellableCoroutine { k ->
        val annul = CancellationSignal()
        val p = BiometricPrompt.Builder(a)
            .setTitle(titre)
            .setSubtitle("SonoWalk")
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
            .setNegativeButton("Code", a.mainExecutor) { _, _ -> if (k.isActive) k.resume(null) }
            .build()
        p.authenticate(BiometricPrompt.CryptoObject(c), annul, a.mainExecutor, object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(r: BiometricPrompt.AuthenticationResult) { if (k.isActive) k.resume(r.cryptoObject?.cipher) }
            override fun onAuthenticationError(code: Int, msg: CharSequence) { if (k.isActive) k.resume(null) }
        })
        k.invokeOnCancellation { annul.cancel() }
    }

    /** Appels de la page (natif.empreinte) : op = dispo | etat | garder | lire | oublier. */
    suspend fun traiter(j: JSONObject): String {
        val r = JSONObject()
        val pid = j.optString("pid")
        if (!dispo()) return r.put("dispo", false).put("a", false).put("erreur", "Pas d'empreinte sur ce téléphone.").toString()
        when (j.optString("op")) {
            "dispo" -> r.put("dispo", true)
            "etat" -> r.put("a", prefs.contains(cleDe(pid)))
            "oublier" -> { prefs.edit().remove(cleDe(pid)).apply(); r.put("ok", true) }
            "garder" -> {
                val code = j.optString("code")
                if (!Regex("^\\d{4}$").matches(code)) return r.put("erreur", "Code invalide.").toString()
                val c = Cipher.getInstance("AES/GCM/NoPadding")
                try { c.init(Cipher.ENCRYPT_MODE, cle(true)) } catch (e: KeyPermanentlyInvalidatedException) {
                    toutOublier(); c.init(Cipher.ENCRYPT_MODE, cle(true))
                }
                val ok = demander(c, "Activer l'empreinte") ?: return r.put("annule", true).toString()
                val chiffre = ok.doFinal(code.toByteArray())
                prefs.edit().putString(cleDe(pid), Base64.encodeToString(ok.iv, Base64.NO_WRAP) + ":" +
                        Base64.encodeToString(chiffre, Base64.NO_WRAP)).apply()
                r.put("ok", true)
            }
            "lire" -> {
                val v = prefs.getString(cleDe(pid), null) ?: return r.put("erreur", "Empreinte pas activée pour ce profil.").toString()
                val (iv, chiffre) = v.split(":").map { Base64.decode(it, Base64.NO_WRAP) }
                val c = Cipher.getInstance("AES/GCM/NoPadding")
                try {
                    c.init(Cipher.DECRYPT_MODE, cle(false) ?: throw KeyPermanentlyInvalidatedException(), GCMParameterSpec(128, iv))
                } catch (e: KeyPermanentlyInvalidatedException) {
                    toutOublier()
                    return r.put("erreur", "Les empreintes du téléphone ont changé : tape ton code, puis réactive l'empreinte.").toString()
                }
                val ok = demander(c, "Ouvrir ton profil") ?: return r.put("annule", true).toString()
                r.put("code", String(ok.doFinal(chiffre)))
            }
            else -> r.put("erreur", "inconnu")
        }
        return r.toString()
    }
}
