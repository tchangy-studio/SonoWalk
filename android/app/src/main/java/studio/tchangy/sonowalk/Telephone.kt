package studio.tchangy.sonowalk

import android.content.ContentUris
import android.content.Context
import android.net.Uri
import android.provider.MediaStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** La musique stockée sur le téléphone (bibliothèque Android), sans aucun serveur. */
class Telephone(private val context: Context) {
    private val cr get() = context.contentResolver

    fun uriTitre(id: String): Uri = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, id.toLong())
    fun uriAlbum(id: String): Uri = ContentUris.withAppendedId(MediaStore.Audio.Albums.EXTERNAL_CONTENT_URI, id.toLong())

    suspend fun albums(tri: String = "recents"): List<Album> = withContext(Dispatchers.IO) {
        val res = mutableListOf<Album>()
        val ordre = if (tri == "az") "${MediaStore.Audio.Albums.ALBUM} COLLATE NOCASE ASC" else "${MediaStore.Audio.Albums.LAST_YEAR} DESC"
        runCatching {
            cr.query(MediaStore.Audio.Albums.EXTERNAL_CONTENT_URI,
                arrayOf(MediaStore.Audio.Albums._ID, MediaStore.Audio.Albums.ALBUM, MediaStore.Audio.Albums.ARTIST, MediaStore.Audio.Albums.LAST_YEAR),
                null, null, ordre)?.use { c ->
                while (c.moveToNext()) {
                    val id = c.getLong(0).toString()
                    res += Album(Source.TELEPHONE, id, c.getString(1) ?: "Sans titre", c.getString(2) ?: "", c.getInt(3).takeIf { it > 0 }, "tel:$id")
                }
            }
        }
        if (tri == "recents") recentsDabord(res) else res
    }

    // « récents » = albums dont un morceau a été ajouté le plus récemment
    private fun recentsDabord(albums: List<Album>): List<Album> {
        val dernier = mutableMapOf<String, Long>()
        runCatching {
            cr.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, arrayOf(MediaStore.Audio.Media.ALBUM_ID, MediaStore.Audio.Media.DATE_ADDED),
                "${MediaStore.Audio.Media.IS_MUSIC} != 0", null, null)?.use { c ->
                while (c.moveToNext()) { val a = c.getLong(0).toString(); dernier[a] = maxOf(dernier[a] ?: 0, c.getLong(1)) }
            }
        }
        return albums.sortedByDescending { dernier[it.id] ?: 0 }
    }

    suspend fun titres(selection: String? = null, args: Array<String>? = null, ordre: String? = null): List<Titre> = withContext(Dispatchers.IO) {
        val res = mutableListOf<Titre>()
        val sel = "${MediaStore.Audio.Media.IS_MUSIC} != 0" + (selection?.let { " AND ($it)" } ?: "")
        runCatching {
            cr.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI,
                arrayOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.TITLE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.ALBUM,
                    MediaStore.Audio.Media.ALBUM_ID, MediaStore.Audio.Media.DURATION, MediaStore.Audio.Media.TRACK),
                sel, args, ordre)?.use { c ->
                while (c.moveToNext()) {
                    val albumId = c.getLong(4).toString()
                    res += Titre(Source.TELEPHONE, c.getLong(0).toString(), c.getString(1) ?: "", c.getString(2)?.takeIf { it != "<unknown>" } ?: "",
                        c.getString(3) ?: "", albumId, c.getLong(5) / 1000, (c.getInt(6) % 1000).takeIf { it > 0 }, "tel:$albumId")
                }
            }
        }
        res
    }

    suspend fun album(id: String): Pair<Album, List<Titre>> {
        val t = titres("${MediaStore.Audio.Media.ALBUM_ID} = ?", arrayOf(id), "${MediaStore.Audio.Media.TRACK} ASC, ${MediaStore.Audio.Media.TITLE} ASC")
        val a = Album(Source.TELEPHONE, id, t.firstOrNull()?.album ?: "Album", t.firstOrNull()?.artiste ?: "", null, "tel:$id")
        return a to t
    }

    suspend fun titre(id: String): Titre? = titres("${MediaStore.Audio.Media._ID} = ?", arrayOf(id)).firstOrNull()
    suspend fun aleatoire(n: Int = 50) = titres().shuffled().take(n)

    suspend fun recherche(q: String): Pair<List<Album>, List<Titre>> {
        val like = "%$q%"
        val t = titres("${MediaStore.Audio.Media.TITLE} LIKE ? OR ${MediaStore.Audio.Media.ARTIST} LIKE ? OR ${MediaStore.Audio.Media.ALBUM} LIKE ?", arrayOf(like, like, like))
        val albums = albums("az").filter { it.nom.contains(q, true) || it.artiste.contains(q, true) }
        return albums to t.take(50)
    }
}
