package studio.tchangy.sonowalk

import android.app.PendingIntent
import android.content.Intent
import android.os.Bundle
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaLibraryService.LibraryParams
import androidx.media3.session.MediaLibraryService.MediaLibrarySession
import androidx.media3.session.MediaSession
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.ListenableFuture
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.launch

/**
 * Le cœur de l'appli : lit la musique en arrière-plan et la présente à Android Auto,
 * à l'écran verrouillé, aux casques Bluetooth et à l'appli elle-même.
 */
@UnstableApi
class ServiceLecture : MediaLibraryService() {
    private lateinit var lecteur: ExoPlayer
    private lateinit var session: MediaLibrarySession
    private lateinit var biblio: Bibliotheque
    private val portee = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val dernieresListes = LinkedHashMap<String, List<MediaItem>>()   // pour lire tout l'album quand on touche un titre
    private val recherches = mutableMapOf<String, List<MediaItem>>()
    private var precedent: String? = null

    override fun onCreate() {
        super.onCreate()
        biblio = Bibliotheque(this)
        lecteur = ExoPlayer.Builder(this)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(), true)
            .setHandleAudioBecomingNoisy(true)
            .build()
        lecteur.addListener(object : Player.Listener {
            override fun onMediaItemTransition(item: MediaItem?, raison: Int) {
                val avant = precedent
                if (raison == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO && avant != null && avant.startsWith("srv:t:") && biblio.reglages.serveurConfigure)
                    portee.launch { biblio.serveur.ecoute(avant.removePrefix("srv:t:")) }
                precedent = item?.mediaId
                if (item != null) habiller(item)
            }
        })
        val ouvrir = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        session = MediaLibrarySession.Builder(this, lecteur, Rappels()).setSessionActivity(ouvrir).build()
    }

    override fun onGetSession(controleur: MediaSession.ControllerInfo): MediaLibrarySession = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        if (!lecteur.playWhenReady || lecteur.mediaItemCount == 0) stopSelf()
    }

    override fun onDestroy() {
        portee.cancel()
        session.release()
        lecteur.release()
        super.onDestroy()
    }

    /** Remplace la pochette du titre en cours par la pochette habillée du skin (Auto, écran verrouillé…). */
    private fun habiller(item: MediaItem) {
        val m = item.mediaMetadata
        if (m.extras?.getBoolean("habille") == true) return
        val skin = biblio.reglages.skin
        portee.launch {
            val brute = Pochettes.charger(this@ServiceLecture, m.extras?.getString("pochette"), 600)
            val img = Pochettes.habiller(brute, m.title?.toString() ?: "", m.artist?.toString() ?: "", skin)
            val octets = kotlinx.coroutines.withContext(Dispatchers.Default) { Pochettes.enOctets(img) }
            val i = lecteur.currentMediaItemIndex
            if (i < 0 || i >= lecteur.mediaItemCount || lecteur.getMediaItemAt(i).mediaId != item.mediaId) return@launch
            val actuel = lecteur.getMediaItemAt(i)
            val extras = Bundle(actuel.mediaMetadata.extras ?: Bundle()).apply { putBoolean("habille", true) }
            lecteur.replaceMediaItem(i, actuel.buildUpon().setMediaMetadata(actuel.mediaMetadata.buildUpon()
                .setArtworkData(octets, MediaMetadata.PICTURE_TYPE_FRONT_COVER).setArtworkUri(null).setExtras(extras).build()).build())
        }
    }

    private suspend fun resoudre(items: List<MediaItem>): List<MediaItem> {
        val res = mutableListOf<MediaItem>()
        for (it in items) {
            val q = it.requestMetadata.searchQuery
            if (it.mediaId.isEmpty() && !q.isNullOrBlank()) {   // « Ok Google, mets … sur SonoWalk »
                res += biblio.recherche(q).filter { r -> r.mediaMetadata.isPlayable == true }.mapNotNull(biblio::pret)
                continue
            }
            var item = it
            if (item.mediaMetadata.title == null) biblio.titreSeul(item.mediaId)?.let { t -> item = biblio.element(t) }
            biblio.pret(item)?.let { p -> res += p }
        }
        return res
    }

    private inner class Rappels : MediaLibrarySession.Callback {
        override fun onGetLibraryRoot(s: MediaLibrarySession, b: MediaSession.ControllerInfo, p: LibraryParams?): ListenableFuture<LibraryResult<MediaItem>> =
            com.google.common.util.concurrent.Futures.immediateFuture(LibraryResult.ofItem(biblio.dossier(Bibliotheque.RACINE, "SonoWalk"), p))

        override fun onGetChildren(s: MediaLibrarySession, b: MediaSession.ControllerInfo, parent: String, page: Int, taille: Int, p: LibraryParams?) =
            portee.future {
                val tout = runCatching { biblio.enfants(parent) }.getOrDefault(emptyList())
                dernieresListes[parent] = tout
                while (dernieresListes.size > 30) dernieresListes.remove(dernieresListes.keys.first())
                val debut = (page * taille).coerceAtMost(tout.size)
                LibraryResult.ofItemList(ImmutableList.copyOf(tout.subList(debut, (debut + taille).coerceAtMost(tout.size))), p)
            }

        override fun onGetItem(s: MediaLibrarySession, b: MediaSession.ControllerInfo, id: String) = portee.future {
            val t = biblio.titreSeul(id)
            if (t != null) LibraryResult.ofItem(biblio.element(t), null) else LibraryResult.ofError<MediaItem>(LibraryResult.RESULT_ERROR_BAD_VALUE)
        }

        override fun onSearch(s: MediaLibrarySession, b: MediaSession.ControllerInfo, q: String, p: LibraryParams?) = portee.future {
            val r = runCatching { biblio.recherche(q) }.getOrDefault(emptyList())
            recherches[q] = r
            s.notifySearchResultChanged(b, q, r.size, p)
            LibraryResult.ofVoid()
        }

        override fun onGetSearchResult(s: MediaLibrarySession, b: MediaSession.ControllerInfo, q: String, page: Int, taille: Int, p: LibraryParams?) = portee.future {
            val r = recherches[q] ?: runCatching { biblio.recherche(q) }.getOrDefault(emptyList())
            val debut = (page * taille).coerceAtMost(r.size)
            LibraryResult.ofItemList(ImmutableList.copyOf(r.subList(debut, (debut + taille).coerceAtMost(r.size))), p)
        }

        override fun onAddMediaItems(s: MediaSession, c: MediaSession.ControllerInfo, items: MutableList<MediaItem>): ListenableFuture<MutableList<MediaItem>> =
            portee.future { resoudre(items).toMutableList() }

        // Un titre touché dans Android Auto : on lit toute la liste où il se trouvait (l'album, la playlist, le mix)
        override fun onSetMediaItems(s: MediaSession, c: MediaSession.ControllerInfo, items: MutableList<MediaItem>, index: Int, position: Long):
            ListenableFuture<MediaSession.MediaItemsWithStartPosition> = portee.future {
            if (items.size == 1 && items[0].mediaId.isNotEmpty()) {
                val id = items[0].mediaId
                val liste = dernieresListes.values.lastOrNull { l -> l.any { it.mediaId == id } && l.all { it.mediaMetadata.isPlayable == true } }
                if (liste != null) {
                    val prets = liste.mapNotNull(biblio::pret)
                    return@future MediaSession.MediaItemsWithStartPosition(prets, prets.indexOfFirst { it.mediaId == id }.coerceAtLeast(0), position)
                }
            }
            MediaSession.MediaItemsWithStartPosition(resoudre(items), index.coerceAtLeast(0), position)
        }
    }
}
