package studio.tchangy.sonowalk

import androidx.media3.common.C
import androidx.media3.common.audio.AudioProcessor.AudioFormat
import androidx.media3.common.audio.AudioProcessor.UnhandledAudioFormatException
import androidx.media3.common.audio.BaseAudioProcessor
import androidx.media3.common.util.UnstableApi
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.*

/**
 * Égaliseur 10 bandes (le même que dans la page : 60 Hz → 16 kHz, ±12 dB, préampli, filtres de Web Audio)
 * et spectre du son réellement joué, pour l'afficheur et les skins animés.
 * Il est placé dans la chaîne audio du lecteur : il marche donc aussi écran éteint, dans la voiture et au casque.
 */
@UnstableApi
class Egaliseur : BaseAudioProcessor() {

    data class Reglage(val actif: Boolean, val preampli: Float, val gains: FloatArray)

    companion object {
        val BANDES = floatArrayOf(60f, 170f, 310f, 600f, 1000f, 3000f, 6000f, 12000f, 14000f, 16000f)
        @Volatile var reglage = Reglage(true, 0f, FloatArray(10))
        @Volatile private var version = 0
        /** « b,m,a,v1…v20 » (0 à 1), comme l'afficheur de la page. */
        @Volatile var spectre: String = ""
        /** Karaoké (18/12) : voix retirée (différence gauche − droite au-dessus de 120 Hz, centre gardé dans les basses). */
        @Volatile var karaoke = false
        /** Slowed / Nightcore (18/12) : vitesse et hauteur ensemble, appliquées par ServiceLecture aux deux lecteurs. */
        @Volatile var vitesse = 1f

        fun regler(actif: Boolean, preampli: Float, gains: FloatArray) {
            val borne = { v: Float -> v.coerceIn(-12f, 12f) }
            reglage = Reglage(actif, borne(preampli), FloatArray(10) { borne(gains.getOrElse(it) { 0f }) })
            version++
        }
    }

    private var vu = -1
    private val coefs = Array(10) { DoubleArray(5) }
    private var memoire = Array(0) { DoubleArray(4) }
    private var gainEntree = 1.0
    private var neutre = true
    private var canaux = 2
    private var taux = 44100
    private val kHaut = DoubleArray(5); private val kBas = DoubleArray(5)          // filtres du karaoké
    private val mHaut = DoubleArray(4); private val mBas = DoubleArray(4); private val mBas2 = DoubleArray(4)
    private val trame = DoubleArray(8)

    // spectre
    private val N = 2048
    private val anneau = FloatArray(N)
    private var pos = 0
    private var depuis = 0
    private val fenetre = DoubleArray(N) { 0.42 - 0.5 * cos(2 * PI * it / N) + 0.08 * cos(4 * PI * it / N) }
    private val lisse = DoubleArray(N / 2)
    private val re = DoubleArray(N)
    private val im = DoubleArray(N)

    override fun onConfigure(f: AudioFormat): AudioFormat {
        if (f.encoding != C.ENCODING_PCM_16BIT && f.encoding != C.ENCODING_PCM_FLOAT) throw UnhandledAudioFormatException(f)
        return f
    }

    override fun onFlush() {
        canaux = inputAudioFormat.channelCount.coerceAtLeast(1)
        taux = inputAudioFormat.sampleRate.coerceAtLeast(8000)
        memoire = Array(canaux * 10) { DoubleArray(4) }
        vu = -1
    }

    override fun onReset() { memoire = Array(0) { DoubleArray(4) }; spectre = "" }

    private fun filtreKaraoke(k: DoubleArray, haut: Boolean) {
        val w0 = 2 * PI * 120.0 / taux; val cw = cos(w0); val al = sin(w0) / (2 * sqrt(0.5))
        val b0 = if (haut) (1 + cw) / 2 else (1 - cw) / 2
        val b1 = if (haut) -(1 + cw) else 1 - cw
        val a0 = 1 + al
        k[0] = b0 / a0; k[1] = b1 / a0; k[2] = b0 / a0; k[3] = -2 * cw / a0; k[4] = (1 - al) / a0
    }
    private fun biquad(k: DoubleArray, m: DoubleArray, x: Double): Double {
        val y = k[0] * x + k[1] * m[0] + k[2] * m[1] - k[3] * m[2] - k[4] * m[3]
        m[1] = m[0]; m[0] = x; m[3] = m[2]; m[2] = y
        return y
    }

    private fun recalculer() {
        vu = version
        filtreKaraoke(kHaut, true); filtreKaraoke(kBas, false)
        val r = reglage
        gainEntree = if (r.actif) 10.0.pow(r.preampli / 20.0) else 1.0
        neutre = !r.actif || (r.preampli == 0f && r.gains.all { it == 0f })
        for (i in 0 until 10) {
            val g = if (r.actif) r.gains[i].toDouble() else 0.0
            val f = min(BANDES[i].toDouble(), taux * 0.45)
            val a = 10.0.pow(g / 40.0)
            val w0 = 2 * PI * f / taux
            val cw = cos(w0); val sw = sin(w0)
            var b0: Double; var b1: Double; var b2: Double; var a0: Double; var a1: Double; var a2: Double
            when (i) {
                0 -> {      // lowshelf (pente 1, comme Web Audio)
                    val al = sw / 2 * sqrt(2.0); val ra = 2 * sqrt(a) * al
                    b0 = a * ((a + 1) - (a - 1) * cw + ra); b1 = 2 * a * ((a - 1) - (a + 1) * cw); b2 = a * ((a + 1) - (a - 1) * cw - ra)
                    a0 = (a + 1) + (a - 1) * cw + ra; a1 = -2 * ((a - 1) + (a + 1) * cw); a2 = (a + 1) + (a - 1) * cw - ra
                }
                9 -> {      // highshelf
                    val al = sw / 2 * sqrt(2.0); val ra = 2 * sqrt(a) * al
                    b0 = a * ((a + 1) + (a - 1) * cw + ra); b1 = -2 * a * ((a - 1) + (a + 1) * cw); b2 = a * ((a + 1) + (a - 1) * cw - ra)
                    a0 = (a + 1) - (a - 1) * cw + ra; a1 = 2 * ((a - 1) - (a + 1) * cw); a2 = (a + 1) - (a - 1) * cw - ra
                }
                else -> {   // peaking, Q 1,4
                    val al = sw / (2 * 1.4)
                    b0 = 1 + al * a; b1 = -2 * cw; b2 = 1 - al * a
                    a0 = 1 + al / a; a1 = -2 * cw; a2 = 1 - al / a
                }
            }
            coefs[i][0] = b0 / a0; coefs[i][1] = b1 / a0; coefs[i][2] = b2 / a0; coefs[i][3] = a1 / a0; coefs[i][4] = a2 / a0
        }
    }

    override fun queueInput(entree: ByteBuffer) {
        val n = entree.remaining()
        if (n == 0) return
        if (vu != version) recalculer()
        entree.order(ByteOrder.nativeOrder())
        val flottant = inputAudioFormat.encoding == C.ENCODING_PCM_FLOAT
        val sortie = replaceOutputBuffer(n)
        val octets = if (flottant) 4 else 2
        val trames = n / (octets * canaux)
        val kara = karaoke && canaux == 2
        for (t in 0 until trames) {
            var mono = 0f
            for (c in 0 until canaux) trame[c.coerceAtMost(7)] = if (flottant) entree.getFloat().toDouble() else entree.getShort() / 32768.0
            if (kara) {
                val v = biquad(kHaut, mHaut, (trame[0] - trame[1]) * 0.5) * 1.4 + biquad(kBas, mBas2, biquad(kBas, mBas, (trame[0] + trame[1]) * 0.35))
                trame[0] = v; trame[1] = v
            }
            for (c in 0 until canaux) {
                var x = trame[c.coerceAtMost(7)]
                if (!neutre) {
                    x *= gainEntree
                    for (b in 0 until 10) {
                        val k = coefs[b]; val m = memoire[c * 10 + b]
                        val y = k[0] * x + k[1] * m[0] + k[2] * m[1] - k[3] * m[2] - k[4] * m[3]
                        m[1] = m[0]; m[0] = x; m[3] = m[2]; m[2] = y
                        x = y
                    }
                    if (x > 1.0) x = 1.0 else if (x < -1.0) x = -1.0
                }
                if (flottant) sortie.putFloat(x.toFloat()) else sortie.putShort((x * 32767.0).roundToInt().toShort())
                mono += x.toFloat()
            }
            anneau[pos] = mono / canaux
            pos = (pos + 1) % N
            if (++depuis >= taux / 30) { depuis = 0; analyser() }
        }
        entree.position(entree.limit())
        sortie.flip()
    }

    // Même calcul que l'analyseur de Web Audio (fenêtre de Blackman, lissage 0,6, -100 à -30 dB), puis les bandes de la page
    private fun analyser() {
        for (i in 0 until N) { re[i] = anneau[(pos + i) % N] * fenetre[i]; im[i] = 0.0 }
        fft()
        val octets = DoubleArray(N / 2)
        for (k in 0 until N / 2) {
            val mag = sqrt(re[k] * re[k] + im[k] * im[k]) / N
            lisse[k] = 0.6 * lisse[k] + 0.4 * mag
            val db = if (lisse[k] > 0) 20 * log10(lisse[k]) else -200.0
            octets[k] = ((db + 100) / 70 * 255).coerceIn(0.0, 255.0)
        }
        val hz = taux.toDouble() / N
        fun bande(f0: Double, f1: Double): Double {
            val i0 = max(1, floor(f0 / hz).toInt()); val i1 = max(i0 + 1, ceil(f1 / hz).toInt())
            var s = 0.0; var i = i0
            while (i < i1 && i < octets.size) { s += octets[i]; i++ }
            return s / (i1 - i0) / 255
        }
        val sb = StringBuilder()
        sb.append("%.3f,%.3f,%.3f".format(java.util.Locale.ROOT, bande(40.0, 250.0), bande(250.0, 4000.0), bande(4000.0, 14000.0)))
        for (i in 0 until 20) {
            val f0 = 40 * 400.0.pow(i / 20.0); val f1 = 40 * 400.0.pow((i + 1) / 20.0)
            sb.append(',').append("%.3f".format(java.util.Locale.ROOT, min(1.0, bande(f0, f1) * (0.85 + 0.35 * i / 19))))
        }
        spectre = sb.toString()
    }

    private fun fft() {
        var j = 0
        for (i in 1 until N) {
            var bit = N shr 1
            while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
            j = j xor bit
            if (i < j) { var t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t }
        }
        var len = 2
        while (len <= N) {
            val ang = -2 * PI / len
            val wr = cos(ang); val wi = sin(ang)
            var i = 0
            while (i < N) {
                var cr = 1.0; var ci = 0.0
                for (k in 0 until len / 2) {
                    val ur = re[i + k]; val ui = im[i + k]
                    val vr = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci
                    val vi = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr
                    re[i + k] = ur + vr; im[i + k] = ui + vi
                    re[i + k + len / 2] = ur - vr; im[i + k + len / 2] = ui - vi
                    val ncr = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = ncr
                }
                i += len
            }
            len = len shl 1
        }
    }
}
