package studio.tchangy.sonowalk

import android.net.Uri
import android.os.Bundle
import android.os.StatFs
import android.webkit.JavascriptInterface
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** Ce que la page peut demander à l'appli (window.SonoWalkAndroid). Rien n'est journalisé ni envoyé ailleurs. */
class Pont(private val a: MainActivity) {
    private val reglages get() = a.relais.reglages

    private fun surLeLecteur(f: (Player) -> Unit) = a.principal.post { a.controleur?.let(f) }

    // ---------------------------------------------------------------- appels asynchrones
    @JavascriptInterface
    fun appel(id: Int, nom: String, args: String) {
        a.portee.launch {
            val j = runCatching { JSONObject(args) }.getOrElse { JSONObject() }
            val r = runCatching {
                when (nom) {
                    "permission" -> JSONObject().put("ok", a.demanderMusique()).toString()
                    "telephone" -> a.locale.traiter(j)
                    "empreinte" -> a.empreinte.traiter(j)
                    "requete" -> withContext(Dispatchers.IO) { a.relais.requete(j) }
                    "garder" -> withContext(Dispatchers.IO) { a.relais.telecharger(j) }
                    "boutique" -> a.achats.boutique()
                    "acheter" -> a.achats.acheter(a, j.optString("id")).also {
                        if (it.contains("\"ok\"")) launch(Dispatchers.IO) { a.relais.synchroniserBoutique() }
                    }
                    "chercherServeurs" -> a.relais.chercher()
                    "essayerServeur" -> withContext(Dispatchers.IO) { a.relais.essayer(j.optString("adresse")) }.also { r ->
                        runCatching { JSONObject(r).optString("avertissement") }.getOrNull()?.takeIf { it.isNotBlank() }?.let { m ->
                            a.principal.post { android.widget.Toast.makeText(a, m, android.widget.Toast.LENGTH_LONG).show() }
                        }
                    }
                    else -> JSONObject().put("erreur", "inconnu").toString()
                }
            }.getOrElse { JSONObject().put("erreur", it.message ?: "erreur").toString() }
            a.repondre(id, r)
        }
    }

    // ---------------------------------------------------------------- réglages
    @JavascriptInterface fun version(): String = runCatching { a.packageManager.getPackageInfo(a.packageName, 0).versionName }.getOrNull() ?: ""
    @JavascriptInterface fun serveur(): String = a.relais.serveur
    @JavascriptInterface fun oublierServeur() = a.relais.changerServeur("")
    /** Feuille de partage d'Android (envoyer les instructions d'installation sur le PC, par mail, message…). */
    @JavascriptInterface
    fun partager(titre: String, texte: String) {
        a.principal.post {
            val i = android.content.Intent(android.content.Intent.ACTION_SEND).setType("text/plain")
                .putExtra(android.content.Intent.EXTRA_SUBJECT, titre).putExtra(android.content.Intent.EXTRA_TEXT, texte)
            runCatching { a.startActivity(android.content.Intent.createChooser(i, titre)) }
        }
    }
    @JavascriptInterface fun skin(id: String) { if (id.isNotBlank()) reglages.skin = id }
    @JavascriptInterface fun barres(couleur: String, clair: Boolean) { a.principal.post { a.barres(couleur, clair) } }

    /** Profil ouvert sur le serveur : Android Auto parcourt la même bibliothèque avec le même jeton Subsonic. */
    @JavascriptInterface
    fun session(json: String) {
        val j = runCatching { JSONObject(json) }.getOrElse { JSONObject() }
        a.relais.sansServeur = j.optString("utilisateur").isBlank()
        if (j.optString("utilisateur").isBlank()) {
            reglages.utilisateur = ""; reglages.jeton = ""; reglages.sel = ""; reglages.profilNom = ""
            return
        }
        reglages.serveurType = "sonowalk"
        reglages.utilisateur = j.optString("utilisateur"); reglages.jeton = j.optString("t"); reglages.sel = j.optString("s")
        reglages.profilNom = j.optString("profil")
        if (j.optString("type") == "parent") a.portee.launch(Dispatchers.IO) { a.relais.synchroniserBoutique() }
        j.optString("skin").takeIf { it.isNotBlank() }?.let { reglages.skin = it }
    }

    @JavascriptInterface
    fun egaliseur(json: String) {
        val j = runCatching { JSONObject(json) }.getOrElse { JSONObject() }
        val g = j.optJSONArray("gains")
        Egaliseur.regler(j.optBoolean("actif", true), j.optDouble("preampli", 0.0).toFloat(),
            FloatArray(10) { (g?.optDouble(it, 0.0) ?: 0.0).toFloat() })
    }

    @JavascriptInterface fun fondu(secondes: Int) { reglages.fondu = secondes }
    @JavascriptInterface fun karaoke(actif: Boolean) { Egaliseur.karaoke = actif }
    @JavascriptInterface fun vitesse(taux: Double) { Egaliseur.vitesse = taux.toFloat().coerceIn(0.5f, 2f) }
    @JavascriptInterface fun favoris(): String = JSONArray(reglages.favorisTelephone.map { "tel-t$it" }).toString()
    @JavascriptInterface fun appareil(): String = reglages.appareil
    @JavascriptInterface fun spectre(): String = Egaliseur.spectre
    @JavascriptInterface fun etat(): String = a.etat

    // ---------------------------------------------------------------- hors ligne
    @JavascriptInterface fun oublierFichier(id: String) { a.relais.fichierHorsLigne(id).delete() }
    @JavascriptInterface fun libre(): String = runCatching { StatFs(a.filesDir.path).availableBytes.toString() }.getOrDefault("0")

    // ---------------------------------------------------------------- lecture
    @JavascriptInterface
    fun lireFile(json: String) {
        val j = JSONObject(json)
        val cle = j.optString("cle")
        val t = j.getJSONArray("titres")
        val items = (0 until t.length()).map { element(t.getJSONObject(it), cle) }
        val index = j.optInt("index", 0).coerceIn(0, (items.size - 1).coerceAtLeast(0))
        val position = j.optLong("position", 0)
        val lecture = j.optBoolean("lecture", true)
        surLeLecteur { p ->
            p.setMediaItems(items, index, position)
            p.prepare()
            p.playWhenReady = lecture
        }
    }

    private fun element(o: JSONObject, cle: String): MediaItem {
        // l'adresse de pochette de la page porte le jeton Subsonic : on ne la donne pas aux autres applis (audit du 03/12)
        val pochette = o.optString("pochette").takeIf { it.isNotBlank() }?.let { p ->
            FournisseurPochettes.depuisPage(p) ?: a.relais.reel(p).takeIf { u -> u.getQueryParameter("t") == null && u.getQueryParameter("p") == null }
        }
        val extras = Bundle().apply {
            putString("cle", cle)   // « uri » et « js » vont au Coffre (jeton Subsonic : jamais dans les métadonnées partagées)
            o.optString("albumId").takeIf { it.isNotBlank() }?.let { putString("albumId", it) }   // fondu : même album ?
            putString("pochette", o.optString("cle").ifBlank { null })
            // pochette trouvée par le serveur (/api/pochette, sans jeton) : c'est elle que la page affiche, on la donne aussi
            // à la notification (07/12 : sans elle, les titres sans image dans le fichier n'avaient pas de pochette)
            o.optString("secours").takeIf { it.startsWith("/api/pochette") }?.let { putString("image", "url:" + a.relais.reel(it)) }
        }
        val radio = o.optBoolean("radio")
        val md = MediaMetadata.Builder().setTitle(o.optString("titre")).setArtist(o.optString("artiste"))
            .setAlbumTitle(o.optString("album").ifBlank { null }).setArtworkUri(pochette)
            .setTrackNumber(o.optInt("piste").takeIf { it > 0 })
            .setIsPlayable(true).setIsBrowsable(false)
            .setMediaType(if (radio) MediaMetadata.MEDIA_TYPE_RADIO_STATION else MediaMetadata.MEDIA_TYPE_MUSIC)
            .setDurationMs(o.optLong("duree").takeIf { it > 0 }?.times(1000))
            .setExtras(extras).build()
        val uri = a.relais.reel(o.optString("uri"))
        Coffre.ranger("app:" + o.optString("id"), o.optString("uri"), o.optString("js"))
        return MediaItem.Builder().setMediaId("app:" + o.optString("id")).setMediaMetadata(md)
            .setRequestMetadata(MediaItem.RequestMetadata.Builder().setMediaUri(uri).setExtras(Bundle().apply { putString("cle", cle) }).build())
            .build()
    }

    @JavascriptInterface
    fun allerA(index: Int, positionMs: Double, lecture: Boolean) = surLeLecteur { p ->
        if (index in 0 until p.mediaItemCount) { p.seekTo(index, positionMs.toLong()); p.playWhenReady = lecture; if (p.playbackState == Player.STATE_IDLE) p.prepare() }
    }
    @JavascriptInterface fun lecture() = surLeLecteur { p -> if (p.playbackState == Player.STATE_ENDED) p.seekTo(0, 0); if (p.playbackState == Player.STATE_IDLE) p.prepare(); p.play() }
    @JavascriptInterface fun pause() = surLeLecteur { it.pause() }
    @JavascriptInterface fun aller(ms: Double) = surLeLecteur { it.seekTo(ms.toLong().coerceAtLeast(0)) }
    @JavascriptInterface fun volume(v: Double) = surLeLecteur { it.volume = v.toFloat().coerceIn(0f, 1f) }
    @JavascriptInterface fun suivant() = surLeLecteur { if (it.hasNextMediaItem()) it.seekToNextMediaItem() }
    @JavascriptInterface fun precedent() = surLeLecteur { it.seekToPrevious() }
    @JavascriptInterface
    fun modes(aleatoire: Boolean, repetition: String) = surLeLecteur {
        it.shuffleModeEnabled = aleatoire
        it.repeatMode = when (repetition) { "tout" -> Player.REPEAT_MODE_ALL; "un" -> Player.REPEAT_MODE_ONE; else -> Player.REPEAT_MODE_OFF }
    }

    /** File en cours : combien de titres sont déjà entiers dans le cache (la musique continue si le serveur coupe). */
    @androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
    @JavascriptInterface
    fun fileGardee(): String {
        val uris = mutableListOf<String>()
        val fait = CountDownLatch(1)
        a.principal.post {
            runCatching { a.controleur?.let { p -> for (i in 0 until p.mediaItemCount) Coffre.uri(p.getMediaItemAt(i))?.let(uris::add) } }
            fait.countDown()
        }
        fait.await(1500, TimeUnit.MILLISECONDS)
        val serveur = a.relais.serveur
        val c = cache(a)
        var titres = 0; var entiers = 0; var octets = 0L
        for (u in uris) {
            val reel = a.relais.reel(u)
            if (serveur.isBlank() || !reel.toString().startsWith(serveur) || reel.path.orEmpty().startsWith("/api/radios")) continue
            titres++
            val cle = cleCache(reel)
            val total = androidx.media3.datasource.cache.ContentMetadata.getContentLength(c.getContentMetadata(cle))
            val garde = c.getCachedBytes(cle, 0, if (total > 0) total else Long.MAX_VALUE)
            octets += garde
            if (total > 0 && garde >= total) entiers++
        }
        return JSONObject().put("titres", titres).put("entiers", entiers).put("octets", octets).toString()
    }

    /** La file en cours dans l'appli, pour que la page la reprenne (appli rouverte, file lancée depuis la voiture…). */
    @JavascriptInterface
    fun file(): String {
        var r = ""
        val fait = CountDownLatch(1)
        a.principal.post {
            runCatching {
                val p = a.controleur
                if (p != null && p.mediaItemCount > 0) {
                    val l = JSONArray()
                    for (i in 0 until p.mediaItemCount) {
                        val it = p.getMediaItemAt(i)
                        val m = it.mediaMetadata
                        val x = m.extras
                        val js = Coffre.js(it)?.takeIf { s -> s.isNotBlank() } ?: jsDepuis(it)
                        l.put(JSONObject().put("id", it.mediaId.removePrefix("app:")).put("uri", Coffre.uri(it) ?: "")
                            .put("titre", m.title?.toString() ?: "").put("artiste", m.artist?.toString() ?: "").put("album", m.albumTitle?.toString() ?: "")
                            .put("duree", (m.durationMs ?: 0) / 1000).put("js", js))
                    }
                    r = JSONObject().put("titres", l).put("index", p.currentMediaItemIndex)
                        .put("cle", p.currentMediaItem?.mediaMetadata?.extras?.getString("cle") ?: "").toString()
                }
            }
            fait.countDown()
        }
        fait.await(1500, TimeUnit.MILLISECONDS)
        return r
    }

    // titre lancé depuis Android Auto : on le décrit comme la page l'aurait fait
    private fun jsDepuis(it: MediaItem): String {
        val m = it.mediaMetadata
        val id = it.mediaId
        val pochette = m.extras?.getString("pochette") ?: ""
        val o = JSONObject().put("title", m.title?.toString() ?: "").put("artist", m.artist?.toString() ?: "")
            .put("album", m.albumTitle?.toString() ?: "").put("duration", (m.durationMs ?: 0) / 1000)
        when {
            id.startsWith("tel:t:") -> o.put("id", "tel-t" + id.removePrefix("tel:t:")).put("coverArt", "tel-a" + pochette.removePrefix("tel:"))
                .put("albumId", "tel-a" + pochette.removePrefix("tel:"))
            id.startsWith("srv:t:") -> o.put("id", id.removePrefix("srv:t:")).put("coverArt", pochette.removePrefix("srv:"))
            else -> o.put("id", id)
        }
        return o.toString()
    }
}
