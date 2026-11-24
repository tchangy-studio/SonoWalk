package studio.tchangy.sonowalk

import android.content.Context
import java.security.MessageDigest

/**
 * Réglages gardés sur le téléphone. Aucun mot de passe n'est stocké : pour un serveur Subsonic,
 * seuls le jeton md5(mot de passe + sel) et le sel le sont (méthode d'authentification Subsonic).
 */
class Reglages(context: Context) {
    private val p = context.getSharedPreferences("sonowalk", Context.MODE_PRIVATE)

    var serveurType: String? get() = p.getString("serveur_type", null); set(v) = p.edit().putString("serveur_type", v).apply()  // "sonowalk" | "subsonic" | null
    var serveurUrl: String get() = p.getString("serveur_url", "") ?: ""; set(v) = p.edit().putString("serveur_url", v.trim().trimEnd('/')).apply()
    var utilisateur: String get() = p.getString("utilisateur", "") ?: ""; set(v) = p.edit().putString("utilisateur", v).apply()
    var jeton: String get() = p.getString("jeton", "") ?: ""; set(v) = p.edit().putString("jeton", v).apply()
    var sel: String get() = p.getString("sel", "") ?: ""; set(v) = p.edit().putString("sel", v).apply()
    var profilNom: String get() = p.getString("profil_nom", "") ?: ""; set(v) = p.edit().putString("profil_nom", v).apply()
    var skin: String get() = p.getString("skin", "retro-99") ?: "retro-99"; set(v) = p.edit().putString("skin", v).apply()

    val serveurConfigure get() = serveurType != null && serveurUrl.isNotBlank() && utilisateur.isNotBlank() && jeton.isNotBlank()

    fun motDePasse(motDePasse: String) {
        val s = (1..12).map { "0123456789abcdef".random() }.joinToString("")
        sel = s
        jeton = md5(motDePasse + s)
    }

    fun oublierServeur() {
        p.edit().remove("serveur_type").remove("serveur_url").remove("utilisateur").remove("jeton").remove("sel").remove("profil_nom").apply()
    }

    companion object {
        fun md5(t: String): String = MessageDigest.getInstance("MD5").digest(t.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
