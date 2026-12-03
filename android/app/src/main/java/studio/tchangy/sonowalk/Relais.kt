package studio.tchangy.sonowalk

import android.content.Context
import android.net.Uri
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpCookie
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * La page est livrée dans l'appli (https://appassets.androidplatform.net). Ce relais lui donne :
 *  - ses fichiers (index.html, js, css, skins, avatars, polices) depuis l'APK ;
 *  - /api, /rest, /share, /skins importés, /telecharger : relayés vers le serveur SonoWalk choisi, avec ses cookies ;
 *  - /natif/pochette/… : les pochettes de la musique du téléphone ;
 *  - les polices Google, gardées dans l'APK (aucune requête vers Google).
 * Pochettes du serveur gardées sur le téléphone : elles s'affichent aussi sans réseau.
 */
class Relais(private val context: Context, private val locale: Locale, private val achats: Achats? = null) {
    val radios by lazy { Radios(context) }
    val reglages = Reglages(context)
    private val prefs = context.getSharedPreferences("sonowalk-relais", Context.MODE_PRIVATE)
    private val cachePochettes = File(context.cacheDir, "pochettes").apply { mkdirs() }
    val dossierHorsLigne = File(context.filesDir, "hors-ligne").apply { mkdirs() }

    val serveur: String get() = reglages.serveurUrl

    // ------------------------------------------------------------------ cookies (session du profil sur le serveur)
    private fun cookies(): MutableMap<String, String> {
        val j = runCatching { JSONObject(prefs.getString("cookies", "{}") ?: "{}") }.getOrElse { JSONObject() }
        return j.keys().asSequence().associateWith { j.getString(it) }.toMutableMap()
    }
    fun enteteCookies(): String = cookies().entries.joinToString("; ") { "${it.key}=${it.value}" }
    private fun noterCookies(c: HttpURLConnection) {
        val l = c.headerFields.entries.filter { it.key.equals("Set-Cookie", true) }.flatMap { it.value }
        if (l.isEmpty()) return
        val m = cookies()
        for (h in l) runCatching { HttpCookie.parse(h) }.getOrNull()?.forEach { k -> if (k.hasExpired() || k.maxAge == 0L) m.remove(k.name) else m[k.name] = k.value }
        prefs.edit().putString("cookies", JSONObject(m as Map<*, *>).toString()).apply()
    }

    fun changerServeur(base: String) {
        reglages.oublierServeur()
        reglages.serveurUrl = base
        if (base.isNotBlank()) reglages.serveurType = "sonowalk"
        prefs.edit().remove("cookies").apply()
    }

    // ------------------------------------------------------------------ adresses
    /** Adresse réelle d'un son ou d'une image donnée par la page. */
    fun reel(u: String): Uri {
        return when {
            u.startsWith("natif:tel/") -> Locale.uriTitre(u.removePrefix("natif:tel/").toLongOrNull() ?: 0)
            u.startsWith("natif:hl/") -> Uri.fromFile(fichierHorsLigne(u.removePrefix("natif:hl/")))
            u.startsWith("/natif/pochette/") || u.startsWith("$ORIGINE/natif/pochette/") ->
                Locale.uriPochette(Uri.parse(u).lastPathSegment?.removePrefix("tel-a")?.toLongOrNull() ?: 0)
            u.startsWith(ORIGINE) -> reel(u.removePrefix(ORIGINE))
            u.startsWith("/api/radios/flux/") -> radios.url(u.removePrefix("/api/radios/flux/").substringBefore('?'))?.let { Uri.parse(it) } ?: reelServeur(u)
            u.startsWith("/") -> reelServeur(u)
            else -> Uri.parse(u)
        }
    }
    private fun reelServeur(chemin: String): Uri {
        if (chemin.startsWith("/rest/getCoverArt")) {
            val f = fichierPochette(chemin)
            if (f.exists()) return Uri.fromFile(f)
        }
        return Uri.parse(serveur + chemin)
    }

    fun fichierHorsLigne(id: String) = File(dossierHorsLigne, sha1(id))

    private fun fichierPochette(chemin: String): File {
        val u = Uri.parse(chemin)
        return File(cachePochettes, sha1("${u.getQueryParameter("id")}@${u.getQueryParameter("size")}") + ".img")
    }

    // ------------------------------------------------------------------ ce que demande la page
    fun intercepter(r: WebResourceRequest): WebResourceResponse? {
        val u = r.url
        val hote = u.host ?: return null
        if (hote == "fonts.googleapis.com") return policeGoogle(u)
        if (hote == "fonts.gstatic.com") return texte(404, "")
        if (hote != HOTE) return null
        val chemin = u.encodedPath ?: "/"
        val complet = chemin + (u.encodedQuery?.let { "?$it" } ?: "")
        return when {
            chemin.startsWith("/natif/pochette/") -> {
                val o = locale.pochette(Uri.decode(chemin.removePrefix("/natif/pochette/")), u.getQueryParameter("t")?.toIntOrNull() ?: 300)
                if (o != null) WebResourceResponse("image/jpeg", null, 200, "OK", mapOf("Cache-Control" to "max-age=86400"), ByteArrayInputStream(o))
                else texte(404, "")
            }
            chemin == "/skins/index.json" -> indexSkins(r, complet)
            // skin de la boutique : seulement s'il a été acheté
            chemin.startsWith("/skins/") && achats?.estEnVente(chemin.split('/')[2]) == true -> {
                val id = chemin.split('/')[2]
                if (id in achats.possedes) skinAchete(id, chemin.removePrefix("/skins/$id/")) ?: texte(404, "") else texte(404, "")
            }
            chemin.startsWith("/boutique/") -> if (chemin == "/boutique/catalogue.json" || chemin.substringAfterLast('/').startsWith("apercu")) actif(chemin) ?: texte(404, "") else texte(404, "")
            chemin.startsWith("/skins/") -> actif(chemin, silencieux = true) ?: if (serveur.isNotBlank()) serveurGet(r, complet) else texte(404, "")
            chemin.startsWith("/api/radios") && r.method == "GET" -> radiosGet(r, chemin, complet)
            chemin.startsWith("/api/") || chemin.startsWith("/rest/") || chemin.startsWith("/share/") || chemin.startsWith("/telecharger/") ->
                if (serveur.isBlank()) horsReseau() else serveurGet(r, complet)
            else -> actif(if (chemin == "/") "/index.html" else chemin) ?: texte(404, "")
        }
    }

    @Suppress("UNUSED_PARAMETER")
    private fun actif(chemin: String, silencieux: Boolean = false): WebResourceResponse? {
        val p = "web" + Uri.decode(chemin).replace("..", "")
        val flux = runCatching { context.assets.open(p) }.getOrNull() ?: return null
        return WebResourceResponse(type(p), if (type(p).startsWith("text/") || p.endsWith(".js") || p.endsWith(".json")) "utf-8" else null,
            200, "OK", mapOf("Cache-Control" to "no-cache"), flux)
    }

    /** Radios : celles du serveur s'il répond, sinon le catalogue gardé sur le téléphone (appli sans serveur, hors de la maison). */
    private fun radiosGet(r: WebResourceRequest, chemin: String, complet: String): WebResourceResponse {
        if (serveur.isNotBlank() && !sansServeur) serveurGet(r, complet, accepterErreur = false)?.let { if (it.statusCode < 500) return it }
        return when {
            chemin == "/api/radios" -> WebResourceResponse("application/json", "utf-8", 200, "OK", mapOf("Cache-Control" to "no-store"),
                ByteArrayInputStream(radios.catalogue().toByteArray()))
            chemin.startsWith("/api/radios/logo/") -> radios.logo(chemin.removePrefix("/api/radios/logo/"))
                ?.let { (o, type) -> WebResourceResponse(type, null, 200, "OK", mapOf("Cache-Control" to "max-age=604800"), ByteArrayInputStream(o)) }
                ?: texte(404, "")
            else -> texte(404, "")
        }
    }

    /** Profil « Ce téléphone » ouvert : les radios et leurs favoris restent sur le téléphone. */
    @Volatile var sansServeur = false

    /** Fichier d'un skin acheté, déchiffré (dans l'APK, il est chiffré avec sa propre clé). */
    fun octetsSkinAchete(id: String, rel: String): ByteArray? {
        val p = "web/boutique/$id/" + Uri.decode(rel).replace("..", "")
        runCatching { context.assets.open("$p.enc").use { it.readBytes() } }.getOrNull()?.let { return Boutique.dechiffrer(id, rel, it) }
        return runCatching { context.assets.open(p).use { it.readBytes() } }.getOrNull()      // aperçu, ou compilation sans chiffrement
    }
    private fun skinAchete(id: String, rel: String): WebResourceResponse? {
        val o = octetsSkinAchete(id, rel) ?: return null
        return WebResourceResponse(type(rel), if (rel.endsWith(".css") || rel.endsWith(".json")) "utf-8" else null, 200, "OK",
            mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(o))
    }

    private fun fichiersAssets(dossier: String): List<String> {
        val l = mutableListOf<String>()
        fun parcourir(d: String) {
            val enfants = context.assets.list(d) ?: return
            if (enfants.isEmpty()) { l += d; return }
            enfants.forEach { parcourir("$d/$it") }
        }
        parcourir(dossier)
        return l.filter { it != dossier }.map { it.removePrefix("$dossier/") }
    }

    /**
     * Profil adulte ouvert sur le serveur : les skins achetés avec ce compte Google y sont apportés une fois,
     * pour toute la famille (page web, télé, autres téléphones). Le serveur les range chiffrés.
     */
    fun synchroniserBoutique() {
        val a = achats ?: return
        if (serveur.isBlank() || sansServeur) return
        val possedes = a.possedes.filter { a.estEnVente(it) }
        if (possedes.isEmpty()) return
        val deja = runCatching {
            val c = ouvrir("$serveur/api/skins/boutique", "GET", null)
            val j = if (c.responseCode == 200) JSONObject(c.inputStream.bufferedReader().readText()) else null
            c.disconnect()
            j?.optJSONArray("ids")?.let { x -> (0 until x.length()).map { x.optString(it) }.toSet() }
        }.getOrNull() ?: return
        for (id in possedes.filter { it !in deja }) runCatching {
            val fichiers = JSONObject()
            for (f in fichiersAssets("web/boutique/$id")) {
                val rel = f.removeSuffix(".enc")
                octetsSkinAchete(id, rel)?.let { fichiers.put(rel, android.util.Base64.encodeToString(it, android.util.Base64.NO_WRAP)) }
            }
            val corps = JSONObject().put("id", id).put("commande", a.commande(id)).put("fichiers", fichiers).toString().toByteArray()
            val c = ouvrir("$serveur/api/skins/boutique", "POST", mapOf("Content-Type" to "application/json"))
            c.doOutput = true
            c.outputStream.use { it.write(corps) }
            c.responseCode
            c.disconnect()
        }
    }

    /** Liste des skins : celle du serveur (skins importés compris) ou celle de l'APK, plus les skins achetés. */
    private fun indexSkins(r: WebResourceRequest, complet: String): WebResourceResponse {
        var liste: org.json.JSONArray? = null
        if (serveur.isNotBlank()) runCatching {
            val c = ouvrir(serveur + complet, "GET", r.requestHeaders)
            if (c.responseCode == 200) liste = org.json.JSONArray(c.inputStream.bufferedReader().readText())
            c.disconnect()
        }
        if (liste == null) liste = runCatching { org.json.JSONArray(context.assets.open("web/skins/index.json").bufferedReader().readText()) }.getOrDefault(org.json.JSONArray())
        val l = liste!!
        val deja = (0 until l.length()).map { l.optString(it) }.toSet()
        achats?.possedes?.filter { achats.estEnVente(it) && it !in deja }?.sorted()?.forEach { l.put(it) }
        return WebResourceResponse("application/json", "utf-8", 200, "OK", mapOf("Cache-Control" to "no-cache"), ByteArrayInputStream(l.toString().toByteArray()))
    }

    private fun policeGoogle(u: Uri): WebResourceResponse {
        val cle = sha1(Uri.decode(u.encodedQuery ?: ""))
        return runCatching { context.assets.open("web/polices/css/$cle.css") }.getOrNull()
            ?.let { WebResourceResponse("text/css", "utf-8", 200, "OK", mapOf("Access-Control-Allow-Origin" to "*"), it) }
            ?: texte(200, "", "text/css")
    }

    private fun serveurGet(r: WebResourceRequest, chemin: String, accepterErreur: Boolean = true): WebResourceResponse? {
        val pochette = chemin.startsWith("/rest/getCoverArt")
        if (pochette) {
            val f = fichierPochette(chemin)
            if (f.exists() && f.length() > 0) return WebResourceResponse("image/jpeg", null, 200, "OK", mapOf("Cache-Control" to "max-age=86400"), f.inputStream())
        }
        return try {
            val c = ouvrir(serveur + chemin, r.method ?: "GET", r.requestHeaders)
            val code = c.responseCode
            noterCookies(c)
            if (!accepterErreur && code != 200) { c.disconnect(); return null }
            val ct = c.contentType ?: "application/octet-stream"
            val mime = ct.substringBefore(';').trim()
            val enc = Regex("charset=([^;]+)", RegexOption.IGNORE_CASE).find(ct)?.groupValues?.get(1)?.trim()
            val flux: InputStream = (if (code < 400) c.inputStream else c.errorStream) ?: ByteArrayInputStream(ByteArray(0))
            if (pochette && code == 200) {
                val o = flux.use { it.readBytes() }
                c.disconnect()
                runCatching { fichierPochette(chemin).writeBytes(o) }
                return WebResourceResponse(mime, enc, 200, "OK", mapOf("Cache-Control" to "max-age=86400"), ByteArrayInputStream(o))
            }
            val entetes = c.headerFields.filterKeys { it != null && !it.equals("Set-Cookie", true) && !it.equals("Content-Length", true)
                && !it.equals("Transfer-Encoding", true) && !it.equals("Content-Encoding", true) }.mapValues { it.value.joinToString(", ") }
            val statut = if (code in 300..399 || code < 100) 502 else code
            WebResourceResponse(mime, enc, statut, c.responseMessage?.ifBlank { null } ?: "OK", entetes,
                object : FilterInputStream(flux) { override fun close() { super.close(); c.disconnect() } })
        } catch (e: IOException) {
            if (accepterErreur) horsReseau() else null
        }
    }

    private fun ouvrir(url: String, methode: String, entetes: Map<String, String>?): HttpURLConnection {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 6000; c.readTimeout = 30000
        c.requestMethod = methode
        c.instanceFollowRedirects = true
        entetes?.forEach { (k, v) ->
            if (!k.equals("Cookie", true) && !k.equals("Host", true) && !k.equals("Origin", true) && !k.equals("Referer", true)
                && !k.equals("Accept-Encoding", true) && !k.equals("Content-Length", true)) c.setRequestProperty(k, v)
        }
        val ck = enteteCookies()
        if (ck.isNotEmpty() && memeServeur(url)) {
            c.setRequestProperty("Cookie", ck)
            c.instanceFollowRedirects = false      // un renvoi ailleurs emporterait les cookies
        }
        return c
    }

    /** L'adresse vise-t-elle bien le serveur SonoWalk choisi (même protocole, hôte et port) ? (audit du 03/12) */
    private fun memeServeur(url: String): Boolean = runCatching {
        val a = URL(url); val b = URL(serveur)
        a.protocol == b.protocol && a.host.equals(b.host, true) && (if (a.port < 0) a.defaultPort else a.port) == (if (b.port < 0) b.defaultPort else b.port)
    }.getOrDefault(false)

    private fun adresseLocale(h: String): Boolean {
        val n = h.lowercase()
        if (!n.contains('.') || n.endsWith(".local") || n.endsWith(".home") || n.endsWith(".lan") || n.endsWith(".internal")) return true
        val p = n.split('.').map { it.toIntOrNull() ?: return false }
        if (p.size != 4) return false
        return p[0] == 10 || p[0] == 127 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && p[1] in 16..31) ||
            (p[0] == 100 && p[1] in 64..127) || (p[0] == 169 && p[1] == 254)
    }

    /** POST, PUT, DELETE de la page (le contenu arrive en base64). */
    fun requete(a: JSONObject): String {
        if (a.optString("chemin").startsWith("/api/radios/favori") && (serveur.isBlank() || sansServeur)) {
            val j = runCatching { JSONObject(String(android.util.Base64.decode(a.optString("corps"), android.util.Base64.DEFAULT))) }.getOrElse { JSONObject() }
            return JSONObject().put("statut", 200).put("entetes", JSONObject().put("Content-Type", "application/json"))
                .put("corps", android.util.Base64.encodeToString(radios.favori(j.optString("id"), j.optBoolean("garde")).toByteArray(), android.util.Base64.NO_WRAP)).toString()
        }
        if (serveur.isBlank()) return JSONObject().put("erreur", "aucun serveur").toString()
        val chemin = a.optString("chemin")
        if (!chemin.startsWith("/") || chemin.startsWith("//") || !memeServeur(serveur + chemin))
            return JSONObject().put("erreur", "adresse refusée").toString()
        return try {
            val e = a.optJSONObject("entetes")
            val entetes = e?.keys()?.asSequence()?.associateWith { e.getString(it) } ?: emptyMap()
            val c = ouvrir(serveur + a.getString("chemin"), a.optString("methode", "POST"), entetes)
            val corps = android.util.Base64.decode(a.optString("corps", ""), android.util.Base64.DEFAULT)
            if (corps.isNotEmpty()) { c.doOutput = true; c.outputStream.use { it.write(corps) } }
            val code = c.responseCode
            noterCookies(c)
            val o = ((if (code < 400) c.inputStream else c.errorStream)?.use { it.readBytes() }) ?: ByteArray(0)
            val ent = JSONObject()
            c.headerFields.forEach { (k, v) -> if (k != null && !k.equals("Set-Cookie", true) && !k.equals("Content-Length", true)
                && !k.equals("Content-Encoding", true) && !k.equals("Transfer-Encoding", true)) ent.put(k, v.joinToString(", ")) }
            c.disconnect()
            JSONObject().put("statut", code).put("entetes", ent).put("corps", android.util.Base64.encodeToString(o, android.util.Base64.NO_WRAP)).toString()
        } catch (e: IOException) {
            JSONObject().put("erreur", e.message ?: "réseau").toString()
        }
    }

    /** Morceau gardé pour le hors ligne, dans les fichiers de l'appli. */
    fun telecharger(a: JSONObject): String {
        val id = a.getString("id")
        val f = fichierHorsLigne(id)
        val tmp = File(f.path + ".part")
        return try {
            val url = reel(a.getString("url")).toString()
            val c = ouvrir(url, "GET", null)
            if (c.responseCode != 200) { val code = c.responseCode; c.disconnect(); return JSONObject().put("erreur", code.toString()).toString() }
            c.inputStream.use { i -> tmp.outputStream().use { o -> i.copyTo(o, 64 * 1024) } }
            c.disconnect()
            if (!tmp.renameTo(f)) throw IOException("écriture impossible")
            JSONObject().put("ok", true).put("taille", f.length()).toString()
        } catch (e: Exception) {
            tmp.delete()
            JSONObject().put("erreur", e.message ?: "réseau").toString()
        }
    }

    /** Cherche un serveur SonoWalk à l'adresse tapée (http/https, port 8090 par défaut). */
    fun essayer(adresse: String): String {
        val a = adresse.trim().trimEnd('/')
        val essais = when {
            a.startsWith("http://") || a.startsWith("https://") -> listOf(a)
            Regex(":\\d+$").containsMatchIn(a) -> listOf("http://$a", "https://$a")
            else -> listOf("https://$a", "http://$a:8090", "http://$a")
        }
        var derniere = "Aucun serveur SonoWalk à cette adresse."
        for (base in essais) {
            try {
                val c = URL("$base/api/profils").openConnection() as HttpURLConnection
                c.connectTimeout = 5000; c.readTimeout = 8000
                val ok = c.responseCode == 200 && runCatching { JSONObject(c.inputStream.bufferedReader().readText()).has("profils") }.getOrDefault(false)
                c.disconnect()
                if (ok) {
                    changerServeur(base)
                    val o = JSONObject().put("ok", true).put("adresse", base)
                    if (base.startsWith("http://") && !adresseLocale(Uri.parse(base).host.orEmpty()))
                        o.put("avertissement", "Attention : ce serveur est joint sans chiffrement (http) hors de la maison. Préfère une adresse en https://.")
                    return o.toString()
                }
                derniere = "Un serveur répond, mais ce n’est pas SonoWalk."
            } catch (e: javax.net.ssl.SSLException) {
                derniere = "Certificat non reconnu par le téléphone : essaie l’adresse en http:// avec le port (ex. 192.168.1.20:8090)."
            } catch (e: IOException) { /* adresse suivante */ }
        }
        return JSONObject().put("erreur", derniere).toString()
    }

    /** Cherche les serveurs SonoWalk sur le réseau du téléphone (port 8090, celui de l'installation). */
    suspend fun chercher(): String = kotlinx.coroutines.coroutineScope {
        val cm = context.getSystemService(android.net.ConnectivityManager::class.java)
        val lp = cm?.getLinkProperties(cm.activeNetwork)
        val moi = lp?.linkAddresses?.map { it.address }?.firstOrNull { it is java.net.Inet4Address && !it.isLoopbackAddress }
            ?: return@coroutineScope JSONObject().put("erreur", "Le téléphone n’est relié à aucun réseau wifi.").toString()
        val o = moi.address
        val limite = kotlinx.coroutines.sync.Semaphore(48)
        val trouves = (1..254).filter { it != (o[3].toInt() and 0xff) }.map { n ->
            async(kotlinx.coroutines.Dispatchers.IO) {
                limite.acquire()
                try {
                    val ip = "${o[0].toInt() and 0xff}.${o[1].toInt() and 0xff}.${o[2].toInt() and 0xff}.$n"
                    val c = URL("http://$ip:8090/api/profils").openConnection() as HttpURLConnection
                    c.connectTimeout = 700; c.readTimeout = 2500
                    try {
                        if (c.responseCode != 200) null
                        else JSONObject(c.inputStream.bufferedReader().readText()).takeIf { it.has("profils") }?.let { j ->
                            JSONObject().put("adresse", "$ip:8090").put("installe", j.optBoolean("installe", true))
                                .put("profils", JSONArray(j.getJSONArray("profils").let { a -> (0 until a.length()).map { a.getJSONObject(it).optString("nom") } }))
                        }
                    } finally { c.disconnect() }
                } catch (e: Exception) { null } finally { limite.release() }
            }
        }.awaitAll().filterNotNull()
        JSONObject().put("serveurs", JSONArray(trouves)).put("reseau", "${o[0].toInt() and 0xff}.${o[1].toInt() and 0xff}.${o[2].toInt() and 0xff}.x").toString()
    }

    // ------------------------------------------------------------------ outils
    private fun texte(code: Int, t: String, mime: String = "text/plain") =
        WebResourceResponse(mime, "utf-8", code, if (code == 200) "OK" else "Erreur", emptyMap(), ByteArrayInputStream(t.toByteArray()))

    /** Pas de réseau : la page reçoit une vraie erreur réseau (fetch rejeté), comme dans un navigateur hors ligne. */
    private fun horsReseau() = WebResourceResponse("text/plain", "utf-8", object : InputStream() {
        override fun read(): Int = throw IOException("hors réseau")
    })

    private fun type(p: String) = when (p.substringAfterLast('.').lowercase()) {
        "html" -> "text/html"; "js", "mjs" -> "text/javascript"; "css" -> "text/css"; "json" -> "application/json"
        "svg" -> "image/svg+xml"; "png" -> "image/png"; "jpg", "jpeg" -> "image/jpeg"; "webp" -> "image/webp"; "gif" -> "image/gif"
        "woff2" -> "font/woff2"; "woff" -> "font/woff"; "ttf" -> "font/ttf"; "mp3" -> "audio/mpeg"; "webmanifest" -> "application/manifest+json"
        else -> "application/octet-stream"
    }

    companion object {
        const val HOTE = "appassets.androidplatform.net"
        const val ORIGINE = "https://$HOTE"
        fun sha1(t: String): String = MessageDigest.getInstance("SHA-1").digest(t.toByteArray()).joinToString("") { "%02x".format(it) }
    }
}
