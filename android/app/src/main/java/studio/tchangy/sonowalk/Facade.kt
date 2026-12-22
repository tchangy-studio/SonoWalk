package studio.tchangy.sonowalk

import android.graphics.*

/**
 * La façade du baladeur, dessinée autour de la pochette (22/12/2026).
 * Android Auto impose son écran à toutes les applis de musique : l'image du titre est la seule surface où SonoWalk
 * garde son visage, et la voiture en tire aussi les couleurs du fond. On y met donc le skin en entier (façade, écran,
 * vumètre, touches) ; le titre et l'artiste n'y sont pas répétés, ils sont déjà écrits à côté.
 * Toutes les mesures sont en fraction du côté de l'image. Les couleurs sont celles des fichiers skins/<id>/skin.css.
 */
object Facade {
    private class Style(
        val fond: IntArray, val marque: Int, val voyant: Int,
        val ecran: IntArray, val bordEcran: Int, val rayonEcran: Float, val epaisseur: Float = .012f,
        val bas: Int, val haut: Int,
        val touche: IntArray, val principale: IntArray, val picto: Int, val pictoPrincipal: Int, val bordTouche: Int, val rondes: Boolean,
        val brosse: Int = 0, val italique: Boolean = false, val cassette: Boolean = false)

    private fun c(vararg v: Long) = IntArray(v.size) { v[it].toInt() }
    private fun i(v: Long) = v.toInt()

    private val styles = mapOf(
        "platine" to Style(c(0xFFF4F5F7, 0xFFD9DCE1, 0xFFC4C8CF, 0xFFDDE0E5), i(0xFF3A4250), i(0xFF4F8FE0),
            c(0xFFE3E8D6, 0xFFD3DAC2), i(0xFF8A9099), .03f, .006f, i(0xFF3A4F66), i(0xFF1E6FD9),
            c(0xFFFFFFFF, 0xFFB9BEC7), c(0xFFFFFFFF, 0xFFB9BEC7), i(0xFF2B3440), i(0xFF1E6FD9), i(0xFF8A9099), true, brosse = 0x0C000000),
        "chrome-liquide" to Style(c(0xFFF4F7FB, 0xFF8E9AAE, 0xFFF4F7FB, 0xFF6B7890), i(0xFF1B2436), i(0xFF5CC8FF),
            c(0xFF12305A, 0xFF050B18), i(0xFF1B2436), .09f, .008f, i(0xFF2F7DE1), i(0xFF7FE3FF),
            c(0xFFFFFFFF, 0xFF8E9AAE), c(0xFF9BE0FF, 0xFF1B6FD0), i(0xFF1B2436), i(0xFFFFFFFF), i(0xFF4A566C), true),
        "retro-99" to Style(c(0xFF34343F, 0xFF2B2B33, 0xFF22222A), i(0xFFF0C050), i(0xFF39FF6A),
            c(0xFF000000, 0xFF050805), i(0xFF55556A), 0f, .008f, i(0xFF39E05A), i(0xFFFFD23A),
            c(0xFFD6D2E2, 0xFFB9B5C8), c(0xFFD6D2E2, 0xFFB9B5C8), i(0xFF17161A), i(0xFF17161A), i(0xFFF4F2FA), false),
        "autoradio" to Style(c(0xFF4A4D52, 0xFF2C2E32, 0xFF1B1C1F), i(0xFFE6E8EB), i(0xFFFF2E2E),
            c(0xFF020402, 0xFF020402), i(0xFF0A0A0B), .01f, .008f, i(0xFF39FF4A), i(0xFFFF2E2E),
            c(0xFF5A5D63, 0xFF2E3034), c(0xFF5A5D63, 0xFF2E3034), i(0xFFD8DADD), i(0xFF39FF4A), i(0xFF0A0A0B), false),
        "champagne" to Style(c(0xFFF3E7C9, 0xFFE0CFA4, 0xFFCDB987), i(0xFF4A3A1C), i(0xFFFF9A1E),
            c(0xFFF7DFA0, 0xFFEBC873), i(0xFF2A2A2A), .012f, .009f, i(0xFF6B4E14), i(0xFFC0392B),
            c(0xFF6A6A6A, 0xFF1E1E1E), c(0xFF6A6A6A, 0xFF1E1E1E), i(0xFFF3E7C9), i(0xFFFFC46A), i(0xFFCDB987), true, brosse = 0x0C000000),
        "k7" to Style(c(0xFF323237, 0xFF1F1F23, 0xFF17171A), i(0xFFF4E6C4), i(0xFFFF7A2A),
            c(0xFFF7ECD2, 0xFFEFE2C2), i(0xFF0B0B0D), .02f, .014f, i(0xFFE8742A), i(0xFFC83825),
            c(0xFFEAE6DC, 0xFFC6C1B5), c(0xFFFF8E42, 0xFFD9541A), i(0xFF22201E), i(0xFF22201E), i(0xFF141416), false, cassette = true),
        "minidisc" to Style(c(0xFF3F7FC0, 0xFF2A64A6, 0xFF1E4F88), i(0xFFE8F1FB), i(0xFFFFB02E),
            c(0xFFC9CDB8, 0xFFB5BAA3), i(0xFF133A66), .03f, .008f, i(0xFF4A5340), i(0xFF1E4F88),
            c(0xFFFFFFFF, 0xFF9EA4AC), c(0xFFFFFFFF, 0xFF9EA4AC), i(0xFF2A3340), i(0xFF1E4F88), i(0xFF6F7781), true, brosse = 0x10000000, italique = true),
        "poche-lcd" to Style(c(0xFFD9D6CF, 0xFFC9C5BC), i(0xFF2E3A8C), i(0xFFFF2A3A),
            c(0xFF8BAC0F, 0xFF8BAC0F), i(0xFF5D5F6E), .03f, .017f, i(0xFF306230), i(0xFF0F380F),
            c(0xFFC2416B, 0xFF8E1F44), c(0xFFC2416B, 0xFF8E1F44), i(0xFFF3E9EE), i(0xFFFFFFFF), i(0xFF5E1430), true, italique = true),
    )

    /** Un skin importé ou de la boutique n'a pas encore sa façade : la pochette reste seule. */
    fun connait(skin: String) = skin in styles
    val skins get() = styles.keys

    fun dessiner(img: Bitmap, graine: String, skin: String, taille: Int): Bitmap {
        val st = styles.getValue(skin)
        val out = Bitmap.createBitmap(taille, taille, Bitmap.Config.ARGB_8888)
        val cv = Canvas(out)
        val s = taille.toFloat()
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        fun degrade(cs: IntArray, haut: Float, bas: Float) = LinearGradient(0f, haut, 0f, bas, cs, null, Shader.TileMode.CLAMP)

        // façade, bord à bord (la voiture arrondit elle-même les coins)
        p.shader = if (skin == "chrome-liquide") LinearGradient(0f, 0f, s, s, st.fond, null, Shader.TileMode.CLAMP) else degrade(st.fond, 0f, s)
        cv.drawRect(0f, 0f, s, s, p); p.shader = null
        if (st.brosse != 0) {
            p.color = st.brosse
            val pas = (s * .008f).coerceAtLeast(3f)
            var x = 0f; while (x < s) { cv.drawRect(x, 0f, x + pas / 2, s, p); x += pas }
        }

        // marque et voyant
        p.color = st.marque
        p.typeface = Typeface.create("sans-serif-black", if (st.italique) Typeface.BOLD_ITALIC else Typeface.BOLD)
        p.textSize = s * .052f; p.letterSpacing = .28f
        cv.drawText("SONOWALK", s * .055f, s * .074f, p)
        p.letterSpacing = 0f
        p.color = st.voyant; p.alpha = 70; cv.drawCircle(s * .93f, s * .055f, s * .026f, p)
        p.alpha = 255; cv.drawCircle(s * .93f, s * .055f, s * .015f, p)

        // écran
        val e = RectF(s * .05f, s * .105f, s * .95f, s * .805f)
        val r = s * st.rayonEcran; val b = s * st.epaisseur
        p.color = st.bordEcran
        cv.drawRoundRect(RectF(e.left - b, e.top - b, e.right + b, e.bottom + b), r + b, r + b, p)
        p.shader = degrade(st.ecran, e.top, e.bottom); cv.drawRoundRect(e, r, r, p); p.shader = null

        // pochette, au carré, aussi grande que l'écran le permet
        val cote = s * .65f
        val pc = RectF(s * .075f, s * .13f, s * .075f + cote, s * .13f + cote)
        cv.save()
        val rp = (r * .7f)
        cv.clipPath(Path().apply { addRoundRect(pc, rp, rp, Path.Direction.CW) })
        val c0 = minOf(img.width, img.height)
        cv.drawBitmap(img, Rect((img.width - c0) / 2, (img.height - c0) / 2, (img.width + c0) / 2, (img.height + c0) / 2), pc, p)
        cv.restore()

        // à droite : les bobines de la cassette, ou le vumètre
        if (st.cassette) bobines(cv, p, s, st) else vumetre(cv, p, s, st, graine)

        // touches
        val y = s * .905f
        touche(cv, p, s * .27f, y, s * .052f, st, false, -1)
        touche(cv, p, s * .5f, y, s * .064f, st, true, 0)
        touche(cv, p, s * .73f, y, s * .052f, st, false, 1)
        return out
    }

    private fun vumetre(cv: Canvas, p: Paint, s: Float, st: Style, graine: String) {
        val n = 14
        val haut = s * .13f; val h = s * .65f / n
        val gx = floatArrayOf(s * .757f, s * .846f); val l = s * .077f
        val g = graine.hashCode()
        for (k in 0..1) {
            val niveau = 7 + ((g and 0xFFF) + k * (1 + (g ushr 12 and 0xFF) % 5)) % 6   // 7 à 12 segments allumés, propres au titre, jamais pareils à gauche et à droite
            for (j in 0 until n) {
                p.color = if (j >= n - 4) st.haut else st.bas
                p.alpha = if (j < niveau) 255 else 38
                val y = haut + (n - 1 - j) * h
                cv.drawRect(gx[k], y + h * .16f, gx[k] + l, y + h * .84f, p)
            }
        }
        p.alpha = 255
    }

    private fun bobines(cv: Canvas, p: Paint, s: Float, st: Style) {
        val x0 = s * .757f; val x1 = s * .923f; val cx = (x0 + x1) / 2
        // rayures de l'étiquette
        p.color = st.bas; cv.drawRect(x0, s * .13f, x0 + s * .022f, s * .78f, p)
        p.color = st.haut; cv.drawRect(x0 + s * .022f, s * .13f, x0 + s * .044f, s * .78f, p)
        val f = RectF(x0 + s * .054f, s * .13f, x1, s * .78f)
        p.color = 0xFF1A1512.toInt(); cv.drawRoundRect(f, s * .012f, s * .012f, p)
        val fx = f.centerX()
        for ((y, bande) in listOf(s * .29f to .05f, s * .62f to .038f)) {
            p.color = 0xFF5A3420.toInt(); cv.drawCircle(fx, y, s * bande, p)
            p.color = 0xFFEDE6DA.toInt(); cv.drawCircle(fx, y, s * .027f, p)
            p.color = 0xFF1A1512.toInt(); cv.drawCircle(fx, y, s * .017f, p)
            p.color = 0xFFEDE6DA.toInt(); p.strokeWidth = s * .006f
            for (a in 0 until 3) { val t = Math.toRadians(a * 60.0 + 15); val dx = (s * .019f * Math.cos(t)).toFloat(); val dy = (s * .019f * Math.sin(t)).toFloat()
                cv.drawLine(fx - dx, y - dy, fx + dx, y + dy, p) }
            p.color = 0xFF1A1512.toInt(); cv.drawCircle(fx, y, s * .008f, p)
        }
    }

    /** sens : -1 précédent, 0 lecture, 1 suivant. */
    private fun touche(cv: Canvas, p: Paint, x: Float, y: Float, r: Float, st: Style, principale: Boolean, sens: Int) {
        val rl = if (st.rondes) r else r * 1.35f
        val hh = if (st.rondes) r else r * .92f
        val coin = if (st.rondes) r else r * .14f
        val bord = r * .06f
        p.color = st.bordTouche
        cv.drawRoundRect(x - rl - bord, y - hh - bord, x + rl + bord, y + hh + bord, coin + bord, coin + bord, p)
        p.shader = LinearGradient(0f, y - hh, 0f, y + hh, if (principale) st.principale else st.touche, null, Shader.TileMode.CLAMP)
        cv.drawRoundRect(x - rl, y - hh, x + rl, y + hh, coin, coin, p); p.shader = null
        p.color = if (principale) st.pictoPrincipal else st.picto
        val t = r * .42f
        if (sens == 0) { triangle(cv, p, x + t * .12f, y, t * 1.05f, 1); return }
        triangle(cv, p, x - sens * t * .2f, y, t * .85f, sens)
        val bx = x + sens * t * .78f
        cv.drawRect(bx - t * .14f, y - t * .85f, bx + t * .14f, y + t * .85f, p)
    }

    private fun triangle(cv: Canvas, p: Paint, x: Float, y: Float, t: Float, sens: Int) = cv.drawPath(Path().apply {
        moveTo(x - sens * t * .8f, y - t); lineTo(x + sens * t, y); lineTo(x - sens * t * .8f, y + t); close()
    }, p)
}
