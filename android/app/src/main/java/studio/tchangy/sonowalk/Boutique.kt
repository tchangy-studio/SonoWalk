package studio.tchangy.sonowalk

import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * Skins de la boutique : chiffrés dans l'APK (AES-GCM), une clé par skin dérivée de la clé de l'appli.
 * La clé de l'appli n'est pas dans le dépôt (android/boutique.properties, comme la clé de signature) :
 * ouvrir l'APK ne donne pas les CSS en clair.
 */
object Boutique {
    private fun cleApp(): ByteArray {
        val m = android.util.Base64.decode(BuildConfig.CLE_BOUTIQUE, android.util.Base64.NO_WRAP)
        val sel = "studio.tchangy.sonowalk".toByteArray()
        return ByteArray(m.size) { (m[it].toInt() xor sel[it % sel.size].toInt()).toByte() }
    }

    private fun cleSkin(id: String): ByteArray {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(cleApp(), "HmacSHA256"))
        return mac.doFinal("skin|$id".toByteArray())
    }

    /** contenu = nonce (12 octets) + texte chiffré ; données associées : « id/chemin ». */
    fun dechiffrer(id: String, rel: String, contenu: ByteArray): ByteArray? = runCatching {
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, SecretKeySpec(cleSkin(id), "AES"), GCMParameterSpec(128, contenu, 0, 12))
        c.updateAAD("$id/$rel".toByteArray())
        c.doFinal(contenu, 12, contenu.size - 12)
    }.getOrNull()
}
