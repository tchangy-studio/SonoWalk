package studio.tchangy.sonowalk

/**
 * Titres favoris, touchés depuis la voiture ou l'écran verrouillé (22/12/2026).
 * Musique du serveur : l'étoile de Navidrome, donc propre au profil et la même partout.
 * Musique du téléphone : une liste gardée sur le téléphone.
 */
class Favoris(private val reglages: Reglages, private val serveur: () -> Subsonic) {
    private val connus = HashMap<String, Boolean>()   // réponses du serveur, pour ne pas redemander à chaque passage

    /** Clé « srv:<id> » ou « tel:<id> », quel que soit le chemin par lequel le titre est arrivé (page, voiture). */
    companion object {
        fun cle(mediaId: String): String? = when {
            mediaId.startsWith("srv:t:") -> "srv:" + mediaId.removePrefix("srv:t:")
            mediaId.startsWith("tel:t:") -> "tel:" + mediaId.removePrefix("tel:t:")
            mediaId.startsWith("app:tel-t") -> "tel:" + mediaId.removePrefix("app:tel-t")
            mediaId.startsWith("app:tel-") -> null
            mediaId.startsWith("app:") -> "srv:" + mediaId.removePrefix("app:")
            else -> null
        }?.takeIf { it.length > 4 }
    }

    /** null : on ne sait pas (serveur injoignable). */
    suspend fun est(cle: String): Boolean? {
        if (cle.startsWith("tel:")) return cle.removePrefix("tel:") in reglages.favorisTelephone
        if (!reglages.serveurConfigure) return null
        connus[compte(cle)]?.let { return it }
        return runCatching { serveur().titre(cle.removePrefix("srv:")).favori }.getOrNull()?.also { connus[compte(cle)] = it }
    }

    suspend fun changer(cle: String, oui: Boolean): Boolean {
        if (cle.startsWith("tel:")) {
            val id = cle.removePrefix("tel:")
            reglages.favorisTelephone = if (oui) reglages.favorisTelephone + id else reglages.favorisTelephone - id
            return true
        }
        if (!reglages.serveurConfigure) return false
        val fait = runCatching { serveur().etoile(cle.removePrefix("srv:"), oui) }.isSuccess
        if (fait) connus[compte(cle)] = oui
        return fait
    }

    // le profil peut changer pendant que le service tourne : chacun ses favoris
    private fun compte(cle: String) = "${reglages.utilisateur}|$cle"
}
