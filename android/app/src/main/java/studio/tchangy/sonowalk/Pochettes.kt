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

    // ------------------------------------------------------------------ habillage
    private val mono = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)

    fun habiller(pochette: Bitmap?, titre: String, artiste: String, skin: String, taille: Int = 720): Bitmap {
        val img = pochette ?: vide("$artiste $titre")
        val out = Bitmap.createBitmap(taille, taille, Bitmap.Config.ARGB_8888)
        val c = Canvas(out)
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        val s = taille.toFloat()
        when (skin) {
            "platine" -> {
                // aluminium brossé, écran LCD pâle, accent bleu
                p.shader = LinearGradient(0f, 0f, 0f, s, intArrayOf(0xFFE9ECEF.toInt(), 0xFFC9CED4.toInt(), 0xFFE2E5E9.toInt()), null, Shader.TileMode.CLAMP)
                c.drawRoundRect(0f, 0f, s, s, s * .06f, s * .06f, p); p.shader = null
                p.color = 0x14000000; for (y in 0 until taille step 3) c.drawLine(0f, y.toFloat(), s, y.toFloat(), p)
                cadre(c, img, s * .12f, s * .06f, s * .76f, p, s * .03f, 0xFF8A939C.toInt())
                lcd(c, s * .06f, s * .84f, s * .88f, s * .13f, 0xFFC8D6C0.toInt(), 0xFF2B3A2A.toInt(), titre, artiste, p, s)
                p.color = 0xFF2F7DE1.toInt(); c.drawCircle(s * .9f, s * .9f, s * .018f, p)
            }
            "chrome-liquide" -> {
                p.shader = RadialGradient(s * .5f, s * .35f, s * .8f, intArrayOf(0xFF2A3B5C.toInt(), 0xFF0B1222.toInt()), null, Shader.TileMode.CLAMP)
                c.drawRect(0f, 0f, s, s, p); p.shader = null
                p.shader = LinearGradient(0f, 0f, s, s, intArrayOf(0xFFF4F7FB.toInt(), 0xFF8E9AAE.toInt(), 0xFFF4F7FB.toInt(), 0xFF6B7890.toInt()), null, Shader.TileMode.CLAMP)
                c.drawRoundRect(s * .1f, s * .04f, s * .9f, s * .8f, s * .12f, s * .12f, p); p.shader = null
                cadre(c, img, s * .14f, s * .08f, s * .72f, p, s * .1f, null)
                lcd(c, s * .08f, s * .83f, s * .84f, s * .14f, 0xCC0D2A4A.toInt(), 0xFF7FE3FF.toInt(), titre, artiste, p, s)
            }
            "retro-99" -> {
                // fenêtre en relief grise, écran LCD vert
                p.color = 0xFF2B2B33.toInt(); c.drawRect(0f, 0f, s, s, p)
                p.color = 0xFF55556A.toInt(); c.drawRect(0f, 0f, s, s * .012f, p); c.drawRect(0f, 0f, s * .012f, s, p)
                p.color = 0xFF111116.toInt(); c.drawRect(0f, s * .988f, s, s, p); c.drawRect(s * .988f, 0f, s, s, p)
                p.color = 0xFF3A3A4A.toInt(); c.drawRect(s * .03f, s * .03f, s * .97f, s * .085f, p)
                p.color = 0xFFB7F5A4.toInt(); p.typeface = mono; p.textSize = s * .04f
                c.drawText("SONOWALK", s * .05f, s * .072f, p)
                cadre(c, img, s * .15f, s * .11f, s * .7f, p, 0f, 0xFF111116.toInt())
                lcd(c, s * .04f, s * .84f, s * .92f, s * .13f, 0xFF0B1A0B.toInt(), 0xFF7CFC5A.toInt(), titre, artiste, p, s)
            }
            else -> {
                val r = Rect(0, 0, taille, taille); c.drawBitmap(img, null, r, p)
            }
        }
        return out
    }

    private fun cadre(c: Canvas, img: Bitmap, x: Float, y: Float, cote: Float, p: Paint, rayon: Float, bord: Int?) {
        val r = RectF(x, y, x + cote, y + cote)
        if (bord != null) { p.color = bord; c.drawRoundRect(RectF(r.left - 4, r.top - 4, r.right + 4, r.bottom + 4), rayon + 4, rayon + 4, p) }
        c.save()
        val chemin = Path().apply { addRoundRect(r, rayon, rayon, Path.Direction.CW) }
        c.clipPath(chemin)
        c.drawBitmap(img, null, r, p)
        c.restore()
    }

    private fun lcd(c: Canvas, x: Float, y: Float, l: Float, h: Float, fond: Int, texte: Int, titre: String, artiste: String, p: Paint, s: Float) {
        p.color = fond; c.drawRoundRect(x, y, x + l, y + h, s * .015f, s * .015f, p)
        p.color = texte; p.typeface = mono
        p.textSize = h * .36f
        c.drawText(TextUtils.couper(titre, p, l - h * .3f), x + h * .15f, y + h * .44f, p)
        p.textSize = h * .28f; p.alpha = 200
        c.drawText(TextUtils.couper(artiste, p, l - h * .3f), x + h * .15f, y + h * .82f, p)
        p.alpha = 255
    }

    fun enOctets(b: Bitmap): ByteArray = ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.JPEG, 88, it) }.toByteArray()
}

object TextUtils {
    fun couper(t: String, p: Paint, largeur: Float): String {
        if (p.measureText(t) <= largeur) return t
        var n = t.length
        while (n > 0 && p.measureText(t.take(n) + "…") > largeur) n--
        return t.take(n) + "…"
    }
}
