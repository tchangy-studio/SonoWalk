package studio.tchangy.sonowalk

import android.content.Context
import android.net.Uri
import android.os.Bundle
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata

/**
 * L'arbre que voient Android Auto et l'appli :
 *   racine → « Ce téléphone » / « Serveur » → Récents, A → Z, Mix aléatoire, Playlists → albums → titres.
 * Identifiants : tel:… pour le téléphone, srv:… pour le serveur.
 */
class Bibliotheque(private val context: Context) {
    val reglages = Reglages(context)
    val telephone = Telephone(context)
    val serveur get() = Subsonic(reglages)

    fun dossier(id: String, titre: String, sousTitre: String? = null, type: Int = MediaMetadata.MEDIA_TYPE_FOLDER_MIXED, pochette: Uri? = null): MediaItem =
        MediaItem.Builder().setMediaId(id).setMediaMetadata(
            MediaMetadata.Builder().setTitle(titre).setSubtitle(sousTitre).setIsBrowsable(true).setIsPlayable(false)
                .setMediaType(type).setArtworkUri(pochette).build()).build()

    fun uriPochette(cle: String?): Uri? = when {
        cle == null -> null
        cle.startsWith("tel:") -> Uri.parse("content://media/external/audio/albumart/${cle.removePrefix("tel:")}")
        cle.startsWith("srv:") && reglages.serveurConfigure -> FournisseurPochettes.uri(cle.removePrefix("srv:"))   // jamais l'adresse avec le jeton
        else -> null
    }

    fun element(a: Album): MediaItem = dossier("${a.source.prefixe}:alb:${a.id}", a.nom, a.artiste, MediaMetadata.MEDIA_TYPE_ALBUM, uriPochette(a.pochette))

    fun element(t: Titre): MediaItem = MediaItem.Builder()
        .setMediaId("${t.source.prefixe}:t:${t.id}")
        .setMediaMetadata(MediaMetadata.Builder().setTitle(t.titre).setArtist(t.artiste).setAlbumTitle(t.album)
            .setTrackNumber(t.piste).setIsBrowsable(false).setIsPlayable(true).setMediaType(MediaMetadata.MEDIA_TYPE_MUSIC)
            .setArtworkUri(uriPochette(t.pochette))
            .setDurationMs(if (t.duree > 0) t.duree * 1000 else null)
            .setExtras(Bundle().apply { putString("pochette", t.pochette); putString("albumId", t.albumId) })
            .build()).build()

    /** Un titre prêt à être lu : on lui ajoute l'adresse de la musique. */
    fun pret(item: MediaItem): MediaItem? {
        val id = item.mediaId
        val uri = when {
            id.startsWith("tel:t:") -> telephone.uriTitre(id.removePrefix("tel:t:"))
            id.startsWith("srv:t:") && reglages.serveurConfigure -> Uri.parse(serveur.flux(id.removePrefix("srv:t:")))
            else -> return null
        }
        return item.buildUpon().setUri(uri).build()
    }

    suspend fun titreSeul(id: String): Titre? = when {
        id.startsWith("tel:t:") -> telephone.titre(id.removePrefix("tel:t:"))
        id.startsWith("srv:t:") && reglages.serveurConfigure -> runCatching { serveur.titre(id.removePrefix("srv:t:")) }.getOrNull()
        else -> null
    }

    suspend fun enfants(parent: String): List<MediaItem> {
        val srv = reglages.serveurConfigure
        return when {
            parent == RACINE -> buildList {
                add(dossier("tel", "Ce téléphone"))
                if (srv) add(dossier("srv", reglages.profilNom.ifBlank { "Serveur" }))
            }
            parent == "tel" -> listOf(dossier("tel:recents", "Récents", type = MediaMetadata.MEDIA_TYPE_FOLDER_ALBUMS),
                dossier("tel:az", "Albums A → Z", type = MediaMetadata.MEDIA_TYPE_FOLDER_ALBUMS),
                dossier("tel:mix", "Mix aléatoire", type = MediaMetadata.MEDIA_TYPE_FOLDER_MIXED))
            parent == "srv" -> listOf(dossier("srv:recents", "Récents", type = MediaMetadata.MEDIA_TYPE_FOLDER_ALBUMS),
                dossier("srv:frequent", "Les plus écoutés", type = MediaMetadata.MEDIA_TYPE_FOLDER_ALBUMS),
                dossier("srv:az", "Albums A → Z", type = MediaMetadata.MEDIA_TYPE_FOLDER_ALBUMS),
                dossier("srv:pl", "Playlists", type = MediaMetadata.MEDIA_TYPE_FOLDER_PLAYLISTS),
                dossier("srv:mix", "Mix aléatoire", type = MediaMetadata.MEDIA_TYPE_FOLDER_MIXED))
            parent == "tel:recents" -> telephone.albums("recents").take(100).map(::element)
            parent == "tel:az" -> telephone.albums("az").map(::element)
            parent == "tel:mix" -> telephone.aleatoire(50).map(::element)
            parent.startsWith("tel:alb:") -> telephone.album(parent.removePrefix("tel:alb:")).second.map(::element)
            !srv -> emptyList()
            parent == "srv:recents" -> serveur.albums("newest", 100).map(::element)
            parent == "srv:frequent" -> serveur.albums("frequent", 100).map(::element)
            parent == "srv:az" -> serveur.albums("alphabeticalByName", 500).map(::element)
            parent == "srv:mix" -> serveur.aleatoire(50).map(::element)
            parent == "srv:pl" -> serveur.playlists().map { (id, nom) -> dossier("srv:pl:$id", nom, type = MediaMetadata.MEDIA_TYPE_PLAYLIST) }
            parent.startsWith("srv:pl:") -> serveur.playlist(parent.removePrefix("srv:pl:")).map(::element)
            parent.startsWith("srv:alb:") -> serveur.album(parent.removePrefix("srv:alb:")).second.map(::element)
            else -> emptyList()
        }
    }

    suspend fun recherche(q: String): List<MediaItem> {
        val (aT, tT) = telephone.recherche(q)
        val (aS, tS) = if (reglages.serveurConfigure) runCatching { serveur.recherche(q) }.getOrDefault(Pair(emptyList<Album>(), emptyList<Titre>())) else Pair(emptyList<Album>(), emptyList<Titre>())
        return tT.map(::element) + tS.map(::element) + aT.map(::element) + aS.map(::element)
    }

    companion object { const val RACINE = "racine" }
}
