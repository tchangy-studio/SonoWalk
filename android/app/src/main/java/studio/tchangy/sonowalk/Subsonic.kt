package studio.tchangy.sonowalk

import android.net.Uri
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

class ErreurServeur(message: String) : Exception(message)

/** Client minimal de l'API Subsonic (Navidrome et serveurs compatibles). */
class Subsonic(private val r: Reglages) {

    fun url(methode: String, params: Map<String, String> = emptyMap()): String {
        val b = Uri.parse("${r.serveurUrl}/rest/$methode").buildUpon()
            .appendQueryParameter("u", r.utilisateur).appendQueryParameter("t", r.jeton).appendQueryParameter("s", r.sel)
            .appendQueryParameter("v", "1.16.1").appendQueryParameter("c", "sonowalk-android").appendQueryParameter("f", "json")
        params.forEach { (k, v) -> b.appendQueryParameter(k, v) }
        return b.build().toString()
    }

    suspend fun appel(methode: String, params: Map<String, String> = emptyMap()): JSONObject = withContext(Dispatchers.IO) {
        val c = URL(url(methode, params)).openConnection() as HttpURLConnection
        c.connectTimeout = 8000; c.readTimeout = 15000
        try {
            if (c.responseCode != 200) throw ErreurServeur("Le serveur a répondu ${c.responseCode}")
            val corps = JSONObject(c.inputStream.bufferedReader().readText()).getJSONObject("subsonic-response")
            if (corps.optString("status") != "ok") throw ErreurServeur(corps.optJSONObject("error")?.optString("message") ?: "Réponse invalide")
            corps
        } finally { c.disconnect() }
    }

    fun flux(id: String) = url("stream", mapOf("id" to id))
    fun pochette(id: String, taille: Int = 600) = url("getCoverArt", mapOf("id" to id, "size" to taille.toString()))

    suspend fun albums(type: String = "newest", taille: Int = 60): List<Album> =
        liste(appel("getAlbumList2", mapOf("type" to type, "size" to taille.toString())).optJSONObject("albumList2"), "album").map(::album)

    suspend fun album(id: String): Pair<Album, List<Titre>> {
        val a = appel("getAlbum", mapOf("id" to id)).getJSONObject("album")
        return album(a) to liste(a, "song").map(::titre)
    }

    suspend fun titre(id: String): Titre = titre(appel("getSong", mapOf("id" to id)).getJSONObject("song"))
    suspend fun aleatoire(n: Int = 50): List<Titre> = liste(appel("getRandomSongs", mapOf("size" to n.toString())).optJSONObject("randomSongs"), "song").map(::titre)

    suspend fun playlists(): List<Pair<String, String>> =
        liste(appel("getPlaylists").optJSONObject("playlists"), "playlist").map { it.getString("id") to it.optString("name") }

    suspend fun playlist(id: String): List<Titre> = liste(appel("getPlaylist", mapOf("id" to id)).optJSONObject("playlist"), "entry").map(::titre)

    suspend fun recherche(q: String): Pair<List<Album>, List<Titre>> {
        val r = appel("search3", mapOf("query" to q, "albumCount" to "20", "songCount" to "30", "artistCount" to "0")).optJSONObject("searchResult3")
        return liste(r, "album").map(::album) to liste(r, "song").map(::titre)
    }

    suspend fun ecoute(id: String) = runCatching { appel("scrobble", mapOf("id" to id, "submission" to "true")) }

    suspend fun favoris(): List<Titre> = liste(appel("getStarred2").optJSONObject("starred2"), "song").map(::titre)
    suspend fun etoile(id: String, oui: Boolean) { appel(if (oui) "star" else "unstar", mapOf("id" to id)) }

    private fun liste(o: JSONObject?, cle: String): List<JSONObject> {
        val a: JSONArray = o?.optJSONArray(cle) ?: return emptyList()
        return (0 until a.length()).map { a.getJSONObject(it) }
    }

    private fun album(a: JSONObject) = Album(Source.SERVEUR, a.getString("id"), a.optString("name", a.optString("title")),
        a.optString("artist"), a.optInt("year").takeIf { it > 0 }, a.optString("coverArt").takeIf { it.isNotEmpty() }?.let { "srv:$it" })

    private fun titre(t: JSONObject) = Titre(Source.SERVEUR, t.getString("id"), t.optString("title"), t.optString("artist"),
        t.optString("album"), t.optString("albumId"), t.optLong("duration"), t.optInt("track").takeIf { it > 0 },
        t.optString("coverArt").takeIf { it.isNotEmpty() }?.let { "srv:$it" }, t.optString("starred").isNotEmpty())
}

/** Connexion à un serveur SonoWalk : choix du profil, puis le serveur donne le compte Subsonic du profil. */
object ServeurSonoWalk {
    data class Profil(val id: String, val nom: String, val couleur: String, val type: String, val codeImage: Boolean)

    suspend fun profils(base: String): List<Profil> = withContext(Dispatchers.IO) {
        val c = URL("${base.trimEnd('/')}/api/profils").openConnection() as HttpURLConnection
        c.connectTimeout = 8000
        try {
            if (c.responseCode != 200) throw ErreurServeur("Pas un serveur SonoWalk (${c.responseCode})")
            val a = JSONObject(c.inputStream.bufferedReader().readText()).getJSONArray("profils")
            (0 until a.length()).map { a.getJSONObject(it) }.filter { it.optBoolean("actif", true) }.map {
                Profil(it.getString("id"), it.getString("nom"), it.optString("couleur", "#FF8A3D"), it.optString("type"), it.optBoolean("a_code_image"))
            }
        } finally { c.disconnect() }
    }

    /** Renvoie (utilisateur, jeton, sel, skin). */
    suspend fun connexion(base: String, profil: String, pin: String?, codeImage: List<Int>?): List<String> = withContext(Dispatchers.IO) {
        val corps = JSONObject().put("profil", profil)
        if (pin != null) corps.put("pin", pin)
        if (codeImage != null) corps.put("code_image", JSONArray(codeImage))
        val c = URL("${base.trimEnd('/')}/api/connexion").openConnection() as HttpURLConnection
        c.requestMethod = "POST"; c.doOutput = true; c.connectTimeout = 8000
        c.setRequestProperty("Content-Type", "application/json")
        try {
            c.outputStream.use { it.write(corps.toString().toByteArray()) }
            val texte = (if (c.responseCode < 400) c.inputStream else c.errorStream)?.bufferedReader()?.readText() ?: "{}"
            val j = JSONObject(texte)
            if (c.responseCode >= 400) throw ErreurServeur(j.optString("detail", "Connexion refusée"))
            val s = j.getJSONObject("subsonic")
            listOf(s.getString("utilisateur"), s.getString("t"), s.getString("s"), j.getJSONObject("profil").optString("skin", "retro-99"))
        } finally { c.disconnect() }
    }
}
