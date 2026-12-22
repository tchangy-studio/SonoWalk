package studio.tchangy.sonowalk

/** D'où vient la musique : le téléphone lui-même, ou un serveur (optionnel). */
enum class Source(val prefixe: String, val nom: String) { TELEPHONE("tel", "Ce téléphone"), SERVEUR("srv", "Serveur") }

data class Album(
    val source: Source,
    val id: String,
    val nom: String,
    val artiste: String,
    val annee: Int? = null,
    val pochette: String? = null,   // clé de pochette, voir Pochettes.charger
)

data class Titre(
    val source: Source,
    val id: String,
    val titre: String,
    val artiste: String,
    val album: String,
    val albumId: String,
    val duree: Long = 0,           // secondes
    val piste: Int? = null,
    val pochette: String? = null,
    val favori: Boolean = false,
)
