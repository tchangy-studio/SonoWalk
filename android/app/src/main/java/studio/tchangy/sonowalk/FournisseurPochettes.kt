package studio.tchangy.sonowalk

import android.content.ContentProvider
import android.content.ContentValues
import android.database.Cursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import java.io.File
import java.io.FileNotFoundException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Pochettes du serveur pour Android Auto, la notification et l'écran verrouillé :
 * content://studio.tchangy.sonowalk.pochettes/srv/<id>.
 *
 * L'adresse getCoverArt du serveur contient le jeton Subsonic du profil (u, t, s) : donnée telle quelle aux autres
 * applis, elle leur ouvrirait toute la bibliothèque. Elle ne sort donc jamais de l'appli (audit sécurité du 03/12) :
 * ce fournisseur va chercher l'image lui-même et ne rend que l'image.
 */
class FournisseurPochettes : ContentProvider() {
    override fun onCreate() = true

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if (mode != "r") throw SecurityException("Lecture seule.")
        val seg = uri.pathSegments
        val id = seg.getOrNull(1) ?: throw FileNotFoundException()
        if (seg.size != 2 || seg[0] != "srv" || !ID_SUR.matches(id)) throw FileNotFoundException()
        val ctx = context ?: throw FileNotFoundException()
        val r = Reglages(ctx)
        if (!r.serveurConfigure) throw FileNotFoundException()
        val dossier = File(ctx.cacheDir, "pochettes-auto").apply { mkdirs() }
        val f = File(dossier, "${Integer.toHexString(r.serveurUrl.hashCode())}-$id")
        if (!f.exists() || f.length() == 0L) {
            val tmp = File(dossier, "${f.name}.part")
            try {
                val c = URL(Subsonic(r).pochette(id, 300)).openConnection() as HttpURLConnection
                c.connectTimeout = 6000; c.readTimeout = 15000
                try {
                    if (c.responseCode != 200 || c.contentType?.startsWith("image/") != true) throw FileNotFoundException()
                    c.inputStream.use { i -> tmp.outputStream().use { o -> i.copyTo(o) } }
                } finally {
                    c.disconnect()
                }
                if (!tmp.renameTo(f)) throw FileNotFoundException()
            } catch (e: Exception) {
                tmp.delete()
                throw FileNotFoundException(e.message)
            }
        }
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun getType(uri: Uri): String = "image/*"
    override fun query(uri: Uri, p: Array<out String>?, s: String?, a: Array<out String>?, o: String?): Cursor? = null
    override fun insert(uri: Uri, v: ContentValues?): Uri? = null
    override fun delete(uri: Uri, s: String?, a: Array<out String>?): Int = 0
    override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<out String>?): Int = 0

    companion object {
        const val AUTORITE = BuildConfig.APPLICATION_ID + ".pochettes"   // la version d'essai a la sienne
        private val ID_SUR = Regex("[A-Za-z0-9_.-]{1,80}")

        fun uri(id: String): Uri? =
            if (ID_SUR.matches(id)) Uri.Builder().scheme("content").authority(AUTORITE).appendPath("srv").appendPath(id).build() else null

        /** Pochette donnée par la page (souvent /rest/getCoverArt?id=…&u=…&t=…&s=…) → adresse sans jeton. */
        fun depuisPage(adresse: String): Uri? =
            if (adresse.contains("getCoverArt")) Uri.parse(adresse).getQueryParameter("id")?.let(::uri) else null
    }
}
