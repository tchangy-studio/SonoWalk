package studio.tchangy.sonowalk

import android.app.Application
import androidx.media3.session.MediaConstants
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Ce que voit Android Auto : dossiers, grille de pochettes, favoris. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class, manifest = Config.NONE)
class VoitureTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Application>()

    @Test fun albumsEnGrilleLeResteEnListe() = runBlocking {
        fun style(id: String, l: List<androidx.media3.common.MediaItem>) =
            l.first { it.mediaId == id }.mediaMetadata.extras!!.getInt(MediaConstants.EXTRAS_KEY_CONTENT_STYLE_BROWSABLE)
        val l = Bibliotheque(ctx).enfants("tel")
        assertEquals(MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_GRID_ITEM, style("tel:recents", l))
        assertEquals(MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_GRID_ITEM, style("tel:az", l))
        assertEquals(MediaConstants.EXTRAS_VALUE_CONTENT_STYLE_LIST_ITEM, style("tel:favoris", l))
    }

    @Test fun memeTitreMemeFavori() {
        assertEquals("srv:abc", Favoris.cle("app:abc")); assertEquals("srv:abc", Favoris.cle("srv:t:abc"))
        assertEquals("tel:12", Favoris.cle("app:tel-t12")); assertEquals("tel:12", Favoris.cle("tel:t:12"))
        assertNull(Favoris.cle("app:")); assertNull(Favoris.cle("tel:alb:3"))
    }

    @Test fun favoriDuTelephoneGarde() = runBlocking {
        val r = Reglages(ctx)
        val f = Favoris(r) { error("aucun serveur demandé") }
        assertEquals(false, f.est("tel:12"))
        assertTrue(f.changer("tel:12", true)); assertEquals(true, Favoris(Reglages(ctx)) { error("") }.est("tel:12"))
        assertTrue(f.changer("tel:12", false)); assertEquals(false, f.est("tel:12"))
        assertNull("sans serveur, on ne sait pas", f.est("srv:abc"))
    }
}
