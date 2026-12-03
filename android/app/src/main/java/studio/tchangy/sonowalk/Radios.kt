package studio.tchangy.sonowalk

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.text.Normalizer

/**
 * Radios sans serveur : le même catalogue que le serveur SonoWalk (Radio Browser, annuaire libre et communautaire,
 * toutes les radios françaises), gardé sur le téléphone et rafraîchi une fois par semaine.
 * Le son vient directement de la radio ; l'égaliseur de l'appli marche dessus. Favoris gardés sur le téléphone.
 */
class Radios(private val context: Context) {
    private val fichier = File(context.filesDir, "radios.json")
    private val logos = File(context.cacheDir, "radios-logos").apply { mkdirs() }
    private val prefs = context.getSharedPreferences("sonowalk-radios", Context.MODE_PRIVATE)
    @Volatile private var stations: List<JSONObject>? = null
    @Volatile private var le = 0L

    private fun charger(): List<JSONObject> {
        stations?.let { return it }
        runCatching {
            val d = JSONObject(fichier.readText())
            le = d.optLong("le")
            val a = d.getJSONArray("stations")
            stations = (0 until a.length()).map { a.getJSONObject(it) }
        }
        return stations ?: emptyList()
    }

    private fun lire(url: String, delai: Int = 30000): String {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 10000; c.readTimeout = delai
        c.setRequestProperty("User-Agent", AGENT)
        try { return c.inputStream.bufferedReader().readText() } finally { c.disconnect() }
    }

    /** Télécharge le catalogue (à faire hors du fil principal). */
    @Synchronized
    fun rafraichirSiVieux(forcer: Boolean = false) {
        charger()
        if (!forcer && stations != null && System.currentTimeMillis() - le < SEMAINE) return
        for (base in ANNUAIRES) {
            val brut = runCatching {
                val l = mutableListOf<JSONObject>()
                var debut = 0
                while (true) {
                    val a = JSONArray(lire("$base/json/stations/bycountrycodeexact/FR?hidebroken=true&order=clickcount&reverse=true&limit=1000&offset=$debut"))
                    for (i in 0 until a.length()) l += a.getJSONObject(i)
                    if (a.length() < 1000 || debut > 20000) break
                    debut += 1000
                }
                l
            }.getOrNull() ?: continue
            val triees = trier(brut)
            if (triees.size < 20) continue
            le = System.currentTimeMillis()
            stations = triees
            runCatching { fichier.writeText(JSONObject().put("le", le).put("stations", JSONArray(triees)).toString()) }
            return
        }
    }

    private fun cle(nom: String) = Normalizer.normalize(nom, Normalizer.Form.NFKD).replace(Regex("\\p{M}+"), "").lowercase().replace(Regex("[^a-z0-9]+"), "")

    // une ligne par radio : à nom égal, le flux direct le plus écouté (les flux HLS en dernier recours) — comme le serveur
    private fun trier(brut: List<JSONObject>): List<JSONObject> {
        val gardees = LinkedHashMap<String, JSONObject>()
        for (x in brut) {
            val nom = x.optString("name").split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ").take(60)
            val url = x.optString("url_resolved").ifBlank { x.optString("url") }.trim()
            if (nom.isEmpty() || !(url.startsWith("http://") || url.startsWith("https://")) || x.optInt("lastcheckok") != 1) continue
            val codec = x.optString("codec").uppercase()
            if ("H.264" in codec) continue
            val logo = x.optString("favicon").takeIf { it.startsWith("http://") || it.startsWith("https://") } ?: ""
            val s = JSONObject().put("id", x.optString("stationuuid")).put("nom", nom).put("url", url).put("hls", x.optInt("hls") == 1)
                .put("codec", if (codec == "UNKNOWN") "" else codec).put("debit", x.optInt("bitrate"))
                .put("genre", x.optString("tags").split(',').map { it.trim() }.filter { it.isNotEmpty() }.joinToString(", ").take(60))
                .put("logoUrl", logo).put("clics", x.optInt("clickcount"))
            val k = cle(nom)
            val d = gardees[k]
            val mieux = d == null || compareValuesBy(s, d, { it.optBoolean("hls") }, { -it.optInt("clics") }, { -it.optInt("debit") }) < 0
            if (mieux) gardees[k] = s
        }
        return gardees.values.sortedByDescending { it.optInt("clics") }
    }

    private fun favoris(): MutableSet<String> = (prefs.getStringSet("favoris", emptySet()) ?: emptySet()).toMutableSet()

    /** Réponse de GET /api/radios, de la même forme que celle du serveur. */
    fun catalogue(): String {
        rafraichirSiVieux()
        val l = charger()
        val pub = JSONArray(l.map { s ->
            JSONObject().put("id", s.optString("id")).put("nom", s.optString("nom")).put("codec", s.optString("codec"))
                .put("debit", s.optInt("debit")).put("genre", s.optString("genre")).put("hls", s.optBoolean("hls"))
                .put("logo", s.optString("logoUrl").isNotEmpty()).apply { if (s.optBoolean("hls")) put("url", s.optString("url")) }
        })
        return JSONObject().put("stations", pub).put("le", le / 1000).put("pays", "FR").put("en_cours", l.isEmpty())
            .put("favoris", JSONArray(favoris().toList())).toString()
    }

    fun favori(id: String, garde: Boolean): String {
        val f = favoris()
        if (garde) f += id else f -= id
        prefs.edit().putStringSet("favoris", f).apply()
        return JSONObject().put("ok", true).toString()
    }

    fun url(id: String): String? = charger().firstOrNull { it.optString("id") == id }?.optString("url")?.takeIf { it.isNotBlank() }

    /** Logo de la radio, pris une fois chez elle puis gardé sur le téléphone. */
    fun logo(id: String): Pair<ByteArray, String>? {
        val f = File(logos, id.replace(Regex("[^A-Za-z0-9-]"), "_"))
        if (f.exists() && f.length() > 0) return f.readBytes() to (File(f.path + ".type").takeIf { it.exists() }?.readText() ?: "image/png")
        val u = charger().firstOrNull { it.optString("id") == id }?.optString("logoUrl")?.takeIf { it.isNotBlank() } ?: return null
        return runCatching {
            val c = URL(u).openConnection() as HttpURLConnection
            c.connectTimeout = 6000; c.readTimeout = 10000; c.setRequestProperty("User-Agent", AGENT)
            try {
                if (c.responseCode != 200) return null
                val type = (c.contentType ?: "image/png").substringBefore(';').trim()
                if (!type.startsWith("image/") || type.contains("svg")) return null
                val o = c.inputStream.use { it.readBytes() }
                if (o.size > 1_500_000) return null
                f.writeBytes(o); File(f.path + ".type").writeText(type)
                o to type
            } finally { c.disconnect() }
        }.getOrNull()
    }

    companion object {
        private const val SEMAINE = 7 * 86400_000L
        private const val AGENT = "SonoWalk-Android/1.0 (lecteur de musique)"
        private val ANNUAIRES = listOf("https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://fi1.api.radio-browser.info")
    }
}
