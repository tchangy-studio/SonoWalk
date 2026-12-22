package studio.tchangy.sonowalk

import androidx.media3.common.MediaItem

/**
 * Ce que la page sait d'un titre et qu'aucune autre appli ne doit voir (audit du 22/12/2026) :
 * son adresse de lecture (avec le jeton Subsonic du profil) et sa fiche complète.
 *
 * Avant, ces deux textes voyageaient dans les « extras » des métadonnées du titre, que la session média
 * transmet à toutes les applis qui s'y branchent (montres, appli compagnon, notifications) : n'importe laquelle
 * pouvait lire l'adresse du serveur et le jeton. Ils restent maintenant dans ce coffre, en mémoire de l'appli
 * (le service de lecture et la page tournent dans le même processus), indexés par l'identifiant du titre.
 */
object Coffre {
    private const val MAX = 5000
    private val uris = object : LinkedHashMap<String, String>(256, 0.75f, true) {
        override fun removeEldestEntry(e: MutableMap.MutableEntry<String, String>?) = size > MAX
    }
    private val fiches = object : LinkedHashMap<String, String>(256, 0.75f, true) {
        override fun removeEldestEntry(e: MutableMap.MutableEntry<String, String>?) = size > MAX
    }

    @Synchronized fun ranger(mediaId: String, uri: String?, js: String?) {
        if (!uri.isNullOrBlank()) uris[mediaId] = uri
        if (!js.isNullOrBlank()) fiches[mediaId] = js
    }
    @Synchronized fun uri(mediaId: String): String? = uris[mediaId]
    @Synchronized fun js(mediaId: String): String? = fiches[mediaId]
    fun uri(it: MediaItem): String? = uri(it.mediaId)
    fun js(it: MediaItem): String? = js(it.mediaId)
}
