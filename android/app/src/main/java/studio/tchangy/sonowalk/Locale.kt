package studio.tchangy.sonowalk

import android.content.ContentUris
import android.content.Context
import android.database.ContentObserver
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.LruCache
import android.util.Size
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.text.Normalizer
import java.text.SimpleDateFormat
import java.util.Date
import java.util.TimeZone

/**
 * La musique du téléphone, présentée à la page comme le ferait un serveur Subsonic :
 * mêmes champs (id, title, artist, album, coverArt…), identifiants préfixés « tel- ».
 * Rien ne sort du téléphone.
 */
class Locale(private val context: Context) {

    private class T(val id: Long, val titre: String, val artiste: String, val artisteId: Long, val album: String, val albumId: Long,
                    val albumArtiste: String?, val duree: Long, val piste: Int, val disque: Int, val annee: Int, val genre: String?,
                    val mime: String, val suffixe: String, val taille: Long, val ajout: Long, val chemin: String, val debit: Int)

    @Volatile private var tous: List<T>? = null
    private val pochettes = LruCache<String, ByteArray>(60)

    init {
        runCatching {
            context.contentResolver.registerContentObserver(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, true,
                object : ContentObserver(Handler(Looper.getMainLooper())) { override fun onChange(selfChange: Boolean) { tous = null } })
        }
    }

    private fun charger(): List<T> {
        tous?.let { return it }
        val res = mutableListOf<T>()
        val cols = mutableListOf(MediaStore.Audio.Media._ID, MediaStore.Audio.Media.TITLE, MediaStore.Audio.Media.ARTIST, MediaStore.Audio.Media.ARTIST_ID,
            MediaStore.Audio.Media.ALBUM, MediaStore.Audio.Media.ALBUM_ID, MediaStore.Audio.Media.DURATION, MediaStore.Audio.Media.TRACK,
            MediaStore.Audio.Media.YEAR, MediaStore.Audio.Media.MIME_TYPE, MediaStore.Audio.Media.DISPLAY_NAME, MediaStore.Audio.Media.SIZE,
            MediaStore.Audio.Media.DATE_ADDED)
        cols += if (Build.VERSION.SDK_INT >= 29) MediaStore.Audio.Media.RELATIVE_PATH else "_data"
        val recent = Build.VERSION.SDK_INT >= 30
        if (recent) cols += listOf("genre", "bitrate", "album_artist")
        runCatching {
            context.contentResolver.query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, cols.toTypedArray(),
                "${MediaStore.Audio.Media.IS_MUSIC} != 0", null, null)?.use { c ->
                while (c.moveToNext()) {
                    val nom = c.getString(10) ?: ""
                    val piste = c.getInt(7)
                    val artiste = c.getString(2)?.takeIf { it != "<unknown>" } ?: ""
                    res += T(c.getLong(0), c.getString(1) ?: nom.substringBeforeLast('.'), artiste, c.getLong(3),
                        c.getString(4) ?: "", c.getLong(5), if (recent) c.getString(16)?.takeIf { it.isNotBlank() && it != "<unknown>" } else null,
                        c.getLong(6), piste % 1000, (piste / 1000).coerceAtLeast(1), c.getInt(8),
                        if (recent) c.getString(14)?.takeIf { it.isNotBlank() } else null,
                        c.getString(9) ?: "audio/mpeg", nom.substringAfterLast('.', "").lowercase(), c.getLong(11), c.getLong(12),
                        (c.getString(13) ?: "").let { if (Build.VERSION.SDK_INT >= 29) it + nom else it },
                        if (recent) (c.getInt(15) / 1000) else 0)
                }
            }
        }
        tous = res
        return res
    }

    // ------------------------------------------------------------------ forme Subsonic
    private val iso = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", java.util.Locale.ROOT).apply { timeZone = TimeZone.getTimeZone("UTC") }

    private fun titre(t: T) = JSONObject().apply {
        put("id", "tel-t${t.id}"); put("parent", "tel-a${t.albumId}"); put("isDir", false); put("type", "music")
        put("title", t.titre); put("artist", t.artiste); put("artistId", "tel-r${t.artisteId}")
        put("album", t.album); put("albumId", "tel-a${t.albumId}"); put("coverArt", "tel-a${t.albumId}")
        put("duration", t.duree / 1000); if (t.piste > 0) put("track", t.piste); put("discNumber", t.disque)
        if (t.annee > 0) put("year", t.annee); t.genre?.let { put("genre", it) }
        put("suffix", t.suffixe); put("contentType", t.mime); put("size", t.taille); if (t.debit > 0) put("bitRate", t.debit)
        put("path", t.chemin); put("created", iso.format(Date(t.ajout * 1000)))
    }

    private fun artisteAlbum(l: List<T>): T? = l.groupingBy { it.artisteId }.eachCount().maxByOrNull { it.value }?.key?.let { id -> l.first { it.artisteId == id } }

    private fun album(id: Long, l: List<T>, avecTitres: Boolean = false) = JSONObject().apply {
        val p = l.first()
        val ref = artisteAlbum(l) ?: p
        put("id", "tel-a$id"); put("name", p.album.ifBlank { "Sans titre" })
        put("artist", p.albumArtiste ?: ref.artiste); put("artistId", "tel-r${ref.artisteId}")
        put("coverArt", "tel-a$id"); put("songCount", l.size); put("duration", l.sumOf { it.duree } / 1000)
        l.maxOf { it.annee }.takeIf { it > 0 }?.let { put("year", it) }
        l.firstNotNullOfOrNull { it.genre }?.let { put("genre", it) }
        put("created", iso.format(Date(l.maxOf { it.ajout } * 1000)))
        if (avecTitres) put("song", JSONArray(l.sortedWith(compareBy({ it.disque }, { it.piste }, { it.titre.lowercase() })).map(::titre)))
    }

    private fun albums(): Map<Long, List<T>> = charger().groupBy { it.albumId }

    private fun plat(s: String) = Normalizer.normalize(s, Normalizer.Form.NFD).replace(Regex("\\p{M}+"), "").lowercase()
    private fun num(s: String?, prefixe: String) = s?.removePrefix(prefixe)?.toLongOrNull()

    /** Une demande de la page : renvoie du JSON (tableau ou objet). */
    suspend fun traiter(a: JSONObject): String = withContext(Dispatchers.IO) {
        runCatching {
            when (a.optString("m")) {
                "albums" -> {
                    val tri = a.optString("type", "newest")
                    val l = albums().map { (id, t) -> Triple(id, t, album(id, t)) }
                    val tries = when (tri) {
                        "alphabeticalByName" -> l.sortedBy { plat(it.third.optString("name")) }
                        "alphabeticalByArtist" -> l.sortedWith(compareBy({ plat(it.third.optString("artist")) }, { plat(it.third.optString("name")) }))
                        "random" -> l.shuffled()
                        "byYear" -> l.sortedByDescending { it.third.optInt("year") }
                        else -> l.sortedByDescending { t -> t.second.maxOf { it.ajout } }
                    }
                    val d = a.optInt("decalage", 0).coerceAtLeast(0); val n = a.optInt("taille", 60).coerceAtLeast(0)
                    JSONArray(tries.drop(d).take(n).map { it.third }).toString()
                }
                "album" -> {
                    val id = num(a.optString("id"), "tel-a") ?: error("Album introuvable")
                    album(id, albums()[id] ?: error("Album introuvable"), true).toString()
                }
                "titre" -> {
                    val id = num(a.optString("id"), "tel-t") ?: error("Titre introuvable")
                    titre(charger().firstOrNull { it.id == id } ?: error("Titre introuvable")).toString()
                }
                "titres" -> {
                    val ids = a.optJSONArray("ids") ?: JSONArray()
                    val parId = charger().associateBy { it.id }
                    JSONArray((0 until ids.length()).mapNotNull { num(ids.optString(it), "tel-t")?.let(parId::get) }.map(::titre)).toString()
                }
                "aleatoire" -> JSONArray(charger().shuffled().take(a.optInt("taille", 30)).map(::titre)).toString()
                "genre" -> {
                    val g = plat(a.optString("genre"))
                    JSONArray(charger().filter { plat(it.genre ?: "") == g }.shuffled().take(a.optInt("n", 200)).map(::titre)).toString()
                }
                "artiste" -> {
                    val id = num(a.optString("id"), "tel-r")
                    JSONArray(charger().filter { it.artisteId == id }.sortedWith(compareBy({ plat(it.album) }, { it.disque }, { it.piste })).map(::titre)).toString()
                }
                "recherche" -> {
                    val q = plat(a.optString("texte")).trim()
                    val tout = charger()
                    val titres = tout.filter { plat(it.titre).contains(q) || plat(it.artiste).contains(q) || plat(it.album).contains(q) }
                    val parAlbum = albums()
                    val alb = parAlbum.filter { (_, l) -> plat(l.first().album).contains(q) || l.any { plat(it.artiste).contains(q) } }
                    val art = tout.filter { plat(it.artiste).contains(q) }.groupBy { it.artisteId }
                    JSONObject().apply {
                        put("artist", JSONArray(art.entries.take(10).map { (id, l) ->
                            JSONObject().put("id", "tel-r$id").put("name", l.first().artiste).put("albumCount", l.map { it.albumId }.distinct().size)
                                .put("coverArt", "tel-a${l.first().albumId}") }))
                        put("album", JSONArray(alb.entries.take(30).map { (id, l) -> album(id, l) }))
                        put("song", JSONArray(titres.take(150).map(::titre)))
                    }.toString()
                }
                else -> error("Demande inconnue")
            }
        }.getOrElse { JSONObject().put("erreur", it.message ?: "Erreur").toString() }
    }

    /** Pochette d'un album du téléphone, en JPEG ; null si l'album n'a pas d'image. */
    fun pochette(cle: String, taille: Int): ByteArray? {
        val id = num(cle, "tel-a") ?: return null
        val k = "$id@$taille"
        pochettes.get(k)?.let { return it }
        val uri = ContentUris.withAppendedId(MediaStore.Audio.Albums.EXTERNAL_CONTENT_URI, id)
        val bmp: Bitmap? = runCatching {
            if (Build.VERSION.SDK_INT >= 29) context.contentResolver.loadThumbnail(uri, Size(taille, taille), null)
            else context.contentResolver.openInputStream(uriPochette(id))?.use { BitmapFactory.decodeStream(it) }
        }.getOrNull() ?: runCatching {
            // pas de pochette d'album : l'image incluse dans le premier fichier de l'album
            val t = charger().firstOrNull { it.albumId == id } ?: return@runCatching null
            val r = android.media.MediaMetadataRetriever()
            try { r.setDataSource(context, uriTitre(t.id)); r.embeddedPicture?.let { BitmapFactory.decodeByteArray(it, 0, it.size) } } finally { r.release() }
        }.getOrNull()
        val o = bmp?.let { b -> ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 86, it) }.toByteArray() } ?: return null
        pochettes.put(k, o)
        return o
    }

    companion object {
        fun uriTitre(id: Long): Uri = ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, id)
        fun uriPochette(albumId: Long): Uri = Uri.parse("content://media/external/audio/albumart/$albumId")
    }
}
