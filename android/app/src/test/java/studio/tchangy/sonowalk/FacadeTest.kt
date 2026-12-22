package studio.tchangy.sonowalk

import android.app.Application
import android.graphics.Bitmap
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** Dessine vraiment chaque façade (moteur graphique d'Android) ; SONOWALK_FACADES=<dossier> garde les images pour les regarder. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class, manifest = Config.NONE)
class FacadeTest {
    private val livres = File("../../skins").listFiles()!!.filter { it.isDirectory }.map { it.name }.toSet()

    @Test fun chaqueSkinLivreASaFacade() = assertEquals(emptySet<String>(), livres - Facade.skins)

    @Test fun dessine() {
        val sortie = System.getenv("SONOWALK_FACADES")?.let { File(it).apply { mkdirs() } }
        val pochette = Pochettes.vide("50 Cent feat. 702 In Da Club")
        for (s in Facade.skins) {
            val img = Pochettes.habiller(null, "In Da Club", "50 Cent feat. 702", s, 720)
            assertEquals(720, img.width); assertEquals(720, img.height)
            assertEquals("$s : la façade couvre les bords", 255, img.getPixel(2, 2) ushr 24)
            sortie?.let { d -> File(d, "$s.png").outputStream().use { img.compress(Bitmap.CompressFormat.PNG, 100, it) } }
            assertTrue("$s : image trop lourde pour la voiture", Pochettes.enOctets(img).size < 250_000)
        }
        assertSame("skin sans façade : la pochette seule", pochette, Pochettes.habiller(pochette, "", "", "inconnu"))
    }
}
