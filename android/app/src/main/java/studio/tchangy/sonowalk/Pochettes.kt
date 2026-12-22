package studio.tchangy.sonowalk

import android.content.Context
import android.graphics.*
import android.os.Build
import android.util.LruCache
import android.util.Size
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URL

/**
 * Pochettes : chargement (téléphone ou serveur) et « habillage » au style du skin choisi.
 * L'image habillée est celle que montrent Android Auto, l'écran verrouillé et les notifications :
 * c'est la seule place où Google nous laisse mettre notre style dans la voiture.
 */
object Pochettes {
    private val cache = LruCache<String, Bitmap>(40)

    suspend fun charger(context: Context, cle: String?, taille: Int = 600): Bitmap? {
        if (cle == null) return null
        val k = "$cle@$taille"
        cache.get(k)?.let { return it }
        val b = withContext(Dispatchers.IO) {
            runCatching {
                when {
                    cle.startsWith("tel:") -> {
                        val uri = Telephone(context).uriAlbum(cle.removePrefix("tel:"))
                        if (Build.VERSION.SDK_INT >= 29) context.contentResolver.loadThumbnail(uri, Size(taille, taille), null) else null
                    }
                    cle.startsWith("srv:") -> {
                        val c = URL(Subsonic(Reglages(context)).pochette(cle.removePrefix("srv:"), taille)).openConnection() as HttpURLConnection
                        c.connectTimeout = 6000; c.readTimeout = 10000
                        try { if (c.responseCode == 200) BitmapFactory.decodeStream(c.inputStream) else null } finally { c.disconnect() }
                    }
                    cle.startsWith("url:") -> {
                        val r = Reglages(context)
                        val u = cle.removePrefix("url:")
                        if (r.serveurUrl.isBlank() || !u.startsWith(r.serveurUrl + "/api/pochette")) null else {
                            val c = URL(u).openConnection() as HttpURLConnection
                            c.connectTimeout = 6000; c.readTimeout = 10000
                            try { if (c.responseCode == 200) BitmapFactory.decodeStream(c.inputStream) else null } finally { c.disconnect() }
                        }
                    }
                    else -> null
                }
            }.getOrNull()
        }
        if (b != null) cache.put(k, b)
        return b
    }

    /** Disque de couleur quand l'album n'a pas d'image (comme dans l'appli web). */
    fun vide(nom: String, taille: Int = 512): Bitmap {
        var h = 2166136261L
        nom.forEach { h = ((h xor it.code.toLong()) * 16777619L) and 0xffffffffL }
        val t1 = ((h ushr 8) % 360).toFloat()
        val bmp = Bitmap.createBitmap(taille, taille, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.shader = LinearGradient(0f, 0f, taille.toFloat(), taille.toFloat(),
            Color.HSVToColor(floatArrayOf(t1, .45f, .85f)), Color.HSVToColor(floatArrayOf((t1 + 40) % 360, .6f, .6f)), Shader.TileMode.CLAMP)
        c.drawRect(0f, 0f, taille.toFloat(), taille.toFloat(), p)
        p.shader = null
        val m = taille / 2f
        p.color = 0xE017161A.toInt(); c.drawCircle(m, m, taille * .32f, p)
        p.color = Color.HSVToColor(floatArrayOf(t1, .45f, .85f)); c.drawCircle(m, m, taille * .11f, p)
        p.color = 0xFF17161A.toInt(); c.drawCircle(m, m, taille * .017f, p)
        return bmp
    }

    /** La pochette dans la façade du skin (voir Facade) ; seule si le skin n'a pas de façade. */
    fun habiller(pochette: Bitmap?, titre: String, artiste: String, skin: String, taille: Int = 720): Bitmap {
        val img = pochette ?: vide("$artiste $titre")
        return if (Facade.connait(skin)) Facade.dessiner(img, "$artiste $titre", skin, taille) else img
    }

    fun enOctets(b: Bitmap): ByteArray = ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 88, it) }.toByteArray()
}
