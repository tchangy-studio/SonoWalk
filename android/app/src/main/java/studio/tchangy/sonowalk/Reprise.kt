package studio.tchangy.sonowalk

import android.os.Build
import android.os.SystemClock
import androidx.media3.common.Player
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * « Reprendre sur cet appareil » (18/12) : le service dit au serveur SonoWalk où en est la lecture (titre, position, file),
 * même écran éteint. Un autre appareil du même profil peut reprendre là ; si c'est fait pendant que le téléphone joue
 * encore, le serveur répond « repris ailleurs » et le téléphone se met en pause. Même protocole que la page web.
 */
class Reprise(private val relais: Relais, private val reglages: Reglages) {
    @Volatile private var cle = ""
    @Volatile private var le = 0.0
    @Volatile private var enCours = false
    private var envoye = 0L
    private var index = -1
    private var joue: Boolean? = null

    /** Appelé souvent sur le fil principal ; n'envoie qu'au changement de titre ou d'état, ou toutes les 15 s en lecture. */
    fun peutEtre(p: Player, portee: CoroutineScope, surAilleurs: (String) -> Unit) {
        if (enCours || p.mediaItemCount == 0 || reglages.serveurType != "sonowalk" || relais.serveur.isBlank() || reglages.utilisateur.isBlank()) return
        val maintenant = SystemClock.elapsedRealtime()
        val i = p.currentMediaItemIndex
        val j = p.playWhenReady && p.playbackState != Player.STATE_ENDED
        if (i == index && j == joue && (!j || maintenant - envoye < 15_000)) return
        val debut = (i - 50).coerceAtLeast(0)
        val fin = (debut + 300).coerceAtMost(p.mediaItemCount)
        val file = JSONArray()
        val ids = StringBuilder()
        for (k in debut until fin) {
            val it = p.getMediaItemAt(k)
            val m = it.mediaMetadata
            val o = m.extras?.getString("js")?.takeIf { s -> s.isNotBlank() }?.let { s -> runCatching { JSONObject(s) }.getOrNull() }
                ?: JSONObject().put("id", it.mediaId.removePrefix("app:")).put("title", m.title?.toString() ?: "")
                    .put("artist", m.artist?.toString() ?: "").put("album", m.albumTitle?.toString() ?: "")
            file.put(o)
            ids.append(it.mediaId).append('|')
        }
        val c = "${fin - debut}-${ids.toString().hashCode().toUInt().toString(36)}"
        val corps = JSONObject().put("appareil", reglages.appareil).put("nom", "l'appli Android (${Build.MODEL})")
            .put("index", i - debut).put("position", p.currentPosition / 1000.0).put("enLecture", j)
            .put("repetition", when (p.repeatMode) { Player.REPEAT_MODE_ALL -> "tout"; Player.REPEAT_MODE_ONE -> "un"; else -> "non" })
            .put("aleatoire", p.shuffleModeEnabled).put("cle", c).put("depuis", le)
        envoye = maintenant; index = i; joue = j
        enCours = true
        portee.launch(Dispatchers.IO) {
            try {
                if (c != cle) corps.put("file", file)
                var rep = envoyer(corps)
                if (rep?.optBoolean("besoinFile") == true) { corps.put("file", file); rep = envoyer(corps) }
                if (rep == null) return@launch
                val ailleurs = rep.optString("reprisAilleurs")
                if (ailleurs.isNotBlank()) {
                    le = 0.0; cle = ""
                    withContext(Dispatchers.Main) { surAilleurs(ailleurs) }
                } else if (rep.has("le")) { le = rep.getDouble("le"); cle = c }
            } finally { enCours = false }
        }
    }

    private fun envoyer(corps: JSONObject): JSONObject? = runCatching {
        val c = URL(relais.serveur + "/api/moi/reprise").openConnection() as HttpURLConnection
        try {
            c.requestMethod = "PUT"; c.connectTimeout = 6000; c.readTimeout = 8000; c.doOutput = true
            c.setRequestProperty("Content-Type", "application/json")
            relais.enteteCookies().takeIf { it.isNotEmpty() }?.let { c.setRequestProperty("Cookie", it) }
            c.outputStream.use { it.write(corps.toString().toByteArray()) }
            if (c.responseCode !in 200..299) null else JSONObject(c.inputStream.bufferedReader().readText())
        } finally { c.disconnect() }
    }.getOrNull()
}
