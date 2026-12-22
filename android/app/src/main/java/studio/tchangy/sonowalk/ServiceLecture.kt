package studio.tchangy.sonowalk

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MediaMetadata
import androidx.media3.common.PlaybackException
import androidx.media3.common.PlaybackParameters
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.ResolvingDataSource
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.CacheWriter
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import androidx.media3.database.StandaloneDatabaseProvider
import android.net.ConnectivityManager
import android.net.Uri
import kotlinx.coroutines.Job
import kotlinx.coroutines.isActive
import androidx.media3.exoplayer.DefaultRenderersFactory
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.audio.AudioSink
import androidx.media3.exoplayer.audio.DefaultAudioSink
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.session.LibraryResult
import androidx.media3.session.MediaLibraryService
import androidx.media3.session.MediaLibraryService.LibraryParams
import androidx.media3.session.MediaLibraryService.MediaLibrarySession
import androidx.media3.session.MediaSession
import androidx.media3.session.CommandButton
import androidx.media3.session.SessionCommand
import androidx.media3.session.SessionCommands
import androidx.media3.session.SessionError
import androidx.media3.session.SessionResult
import com.google.common.collect.ImmutableList
import com.google.common.util.concurrent.ListenableFuture
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.guava.future
import kotlinx.coroutines.launch
import kotlinx.coroutines.delay
import android.os.SystemClock
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Le cœur de l'appli : lit la musique en arrière-plan (file entière, même écran éteint), passe le son dans
 * l'égaliseur, et présente la bibliothèque à Android Auto, à l'écran verrouillé et aux casques.
 */
@UnstableApi
class ServiceLecture : MediaLibraryService() {
    companion object {
        /** Android Auto, l'Assistant, les montres et casques Google, et les commandes du système (Bluetooth, touches média). */
        private val CONTROLEURS_ADMIS = setOf(
            "com.google.android.projection.gearhead", "com.google.android.carassistant",
            "com.google.android.googlequicksearchbox", "com.google.android.wearable.app",
            "com.google.android.apps.wearables.maestro.companion", "com.android.systemui", "com.android.bluetooth",
            "android.media.session.MediaController")

        /** Ce qu'une télécommande inconnue (montre, bracelet) a le droit de faire. */
        private val TELECOMMANDE = Player.Commands.Builder().addAll(
            Player.COMMAND_PLAY_PAUSE, Player.COMMAND_STOP,
            Player.COMMAND_SEEK_TO_NEXT, Player.COMMAND_SEEK_TO_PREVIOUS,
            Player.COMMAND_SEEK_TO_NEXT_MEDIA_ITEM, Player.COMMAND_SEEK_TO_PREVIOUS_MEDIA_ITEM,
            Player.COMMAND_GET_CURRENT_MEDIA_ITEM, Player.COMMAND_GET_METADATA,
            // volume : la montre règle le volume du téléphone (demande de Stéphane, 22/12)
            Player.COMMAND_GET_DEVICE_VOLUME, Player.COMMAND_ADJUST_DEVICE_VOLUME_WITH_FLAGS,
            Player.COMMAND_SET_DEVICE_VOLUME_WITH_FLAGS, Player.COMMAND_ADJUST_DEVICE_VOLUME,
            Player.COMMAND_SET_DEVICE_VOLUME, Player.COMMAND_GET_VOLUME, Player.COMMAND_SET_VOLUME).build()
    }
    // boutons ajoutés à côté de « suivant » (voiture, notification, écran verrouillé)
    private val cmdFavori = SessionCommand("studio.tchangy.sonowalk.FAVORI", Bundle.EMPTY)
    private val cmdAleatoire = SessionCommand("studio.tchangy.sonowalk.ALEATOIRE", Bundle.EMPTY)
    private lateinit var favoris: Favoris
    private var favori: Boolean? = null          // titre en cours : favori, pas favori, ou on ne sait pas (pas de bouton)
    private var skinPose = ""
    private lateinit var lecteur: ExoPlayer
    private lateinit var session: MediaLibrarySession
    private lateinit var biblio: Bibliotheque
    private lateinit var relais: Relais
    private val portee = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val dernieresListes = LinkedHashMap<String, List<MediaItem>>()   // pour lire tout l'album quand on touche un titre
    private val recherches = mutableMapOf<String, List<MediaItem>>()
    private var precedent: String? = null
    private var erreursDeSuite = 0
    private lateinit var cacheFactory: CacheDataSource.Factory
    private var avance: Job? = null
    private var gardees = setOf<String>()
    private var enPauseDepuis = 0L
    // fondu enchaîné (18/12) : un deuxième lecteur, sans focus audio, rejoue la fin du titre qui s'éteint pendant que
    // le lecteur principal passe au suivant et monte ; préparé quelques secondes avant, à la bonne position
    private lateinit var queue: ExoPlayer
    private var fonduPrepare: String? = null
    private var fonduSaute: String? = null
    private var enFondu = false
    private var fonduDebut = 0L
    private var fonduDuree = 0L
    private var fonduVolume = 1f
    private var notreSaut = false
    private lateinit var reprise: Reprise

    override fun onCreate() {
        super.onCreate()
        biblio = Bibliotheque(this)
        relais = Relais(this, Locale(this))   // (sans boutique : le service ne sert que le son)
        // le son du serveur SonoWalk (radios comprises) demande la session du profil : on joint ses cookies
        val http = DefaultHttpDataSource.Factory().setUserAgent("SonoWalk-Android").setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(6000).setReadTimeoutMs(8000)
            // 15/12 : une connexion gardée ouverte pendant une pause meurt en silence en 5G/VPN ; à la reprise le lecteur
            // attendait 20 s sur elle avant d'en rouvrir une (≈ 30 s de silence). Plus de connexion réutilisée, délai court.
            .setDefaultRequestProperties(mapOf("Connection" to "close"))
        val avecCookies = ResolvingDataSource.Factory(http) { spec ->
            val s = relais.serveur
            if (s.isNotBlank() && spec.uri.toString().startsWith(s)) {
                val ck = relais.enteteCookies()
                if (ck.isNotEmpty()) spec.withAdditionalHeaders(mapOf("Cookie" to ck)) else spec
            } else spec
        }
        // la musique du serveur passe par un cache : la file en cours y est gardée d'avance (voir garderLaFile)
        cacheFactory = CacheDataSource.Factory().setCache(cache(this)).setUpstreamDataSourceFactory(avecCookies)
            .setCacheKeyFactory { spec -> cleCache(spec.uri) }
        val enCache = ResolvingDataSource.Factory(cacheFactory) { spec -> spec.buildUpon().setFlags(spec.flags or DataSpec.FLAG_DONT_CACHE_IF_LENGTH_UNKNOWN).build() }
        val sources = DefaultDataSource.Factory(this, enCache)
        val usine = object : DefaultRenderersFactory(this) {
            override fun buildAudioSink(context: Context, enableFloatOutput: Boolean, enableAudioTrackPlaybackParams: Boolean): AudioSink =
                DefaultAudioSink.Builder(context).setEnableFloatOutput(enableFloatOutput)
                    .setEnableAudioTrackPlaybackParams(enableAudioTrackPlaybackParams)
                    .setAudioProcessors(arrayOf(Egaliseur())).build()
        }
        lecteur = ExoPlayer.Builder(this, usine)
            .setMediaSourceFactory(DefaultMediaSourceFactory(sources))
            .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(), true)
            .setHandleAudioBecomingNoisy(true)
            .setWakeMode(C.WAKE_MODE_NETWORK)
            .build()
        queue = ExoPlayer.Builder(this, usine)
            .setMediaSourceFactory(DefaultMediaSourceFactory(sources))
            .setAudioAttributes(AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(), false)
            .build()
        reprise = Reprise(relais, biblio.reglages)
        favoris = Favoris(biblio.reglages) { biblio.serveur }
        portee.launch {
            while (isActive) {
                runCatching { surveillerFondu() }
                // skin changé pendant l'écoute : la façade suit tout de suite, sans attendre le titre suivant
                runCatching { if (skinPose.isNotEmpty() && skinPose != biblio.reglages.skin) lecteur.currentMediaItem?.let(::habiller) }
                runCatching {
                    val v = Egaliseur.vitesse
                    if (lecteur.playbackParameters.speed != v) {
                        lecteur.playbackParameters = PlaybackParameters(v, v)
                        queue.playbackParameters = PlaybackParameters(v, v)
                    }
                }
                runCatching { reprise.peutEtre(lecteur, portee) { ou -> lecteur.pause(); android.widget.Toast.makeText(applicationContext, "La musique continue sur $ou", android.widget.Toast.LENGTH_LONG).show() } }
                delay(if (enFondu || fonduPrepare != null) 40 else 250)
            }
        }
        lecteur.addListener(object : Player.Listener {
            override fun onMediaItemTransition(item: MediaItem?, raison: Int) {
                if (enFondu && !notreSaut) finirFondu()      // titre changé à la main pendant un fondu
                notreSaut = false
                val avant = precedent
                // écoutes notées par le serveur pour ce qui se joue depuis Android Auto (la page note les siennes)
                if (raison == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO && avant != null && avant.startsWith("srv:t:") && biblio.reglages.serveurConfigure)
                    portee.launch { biblio.serveur.ecoute(avant.removePrefix("srv:t:")) }
                precedent = item?.mediaId
                if (item != null) habiller(item)
                if (item?.mediaId != avant) relireFavori()
            }
            override fun onShuffleModeEnabledChanged(actif: Boolean) { boutons(); garderLaFile() }
            override fun onIsPlayingChanged(joue: Boolean) { if (joue) erreursDeSuite = 0 }
            // reprise après une longue pause (15/12) : on repart d'une connexion neuve au lieu d'attendre l'ancienne
            override fun onPlayWhenReadyChanged(joue: Boolean, raison: Int) {
                val maintenant = android.os.SystemClock.elapsedRealtime()
                if (!joue) { enPauseDepuis = maintenant; annulerFondu(); return }
                val longue = enPauseDepuis > 0 && maintenant - enPauseDepuis > 20_000
                enPauseDepuis = 0
                val radio = lecteur.currentMediaItem?.mediaMetadata?.mediaType == androidx.media3.common.MediaMetadata.MEDIA_TYPE_RADIO_STATION
                if (longue && !radio && lecteur.isCurrentMediaItemSeekable && lecteur.playbackState != Player.STATE_IDLE) lecteur.seekTo(lecteur.currentPosition)
            }
            override fun onTimelineChanged(tl: androidx.media3.common.Timeline, raison: Int) {
                if (raison == Player.TIMELINE_CHANGE_REASON_PLAYLIST_CHANGED) garderLaFile()
            }
            // titre illisible (fichier abîmé, plus de réseau) : on passe au suivant, sans tourner en rond
            override fun onPlayerError(e: PlaybackException) {
                erreursDeSuite++
                if (erreursDeSuite <= 5 && lecteur.hasNextMediaItem()) {
                    lecteur.seekToNextMediaItem()
                    lecteur.prepare()
                    lecteur.play()
                }
            }
        })
        val ouvrir = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        session = MediaLibrarySession.Builder(this, lecteur, Rappels()).setSessionActivity(ouvrir).setCustomLayout(disposition()).build()
    }

    // ---------------------------------------------------------------- favori et aléatoire
    private fun disposition(): ImmutableList<CommandButton> {
        val l = ImmutableList.builder<CommandButton>()
        val f = favori
        if (f != null) l.add(CommandButton.Builder(if (f) CommandButton.ICON_HEART_FILLED else CommandButton.ICON_HEART_UNFILLED)
            .setCustomIconResId(if (f) R.drawable.ic_coeur_plein else R.drawable.ic_coeur)
            .setDisplayName(if (f) "Retirer des favoris" else "Ajouter aux favoris").setSessionCommand(cmdFavori).build())
        val a = lecteur.shuffleModeEnabled
        l.add(CommandButton.Builder(if (a) CommandButton.ICON_SHUFFLE_ON else CommandButton.ICON_SHUFFLE_OFF)
            .setCustomIconResId(if (a) R.drawable.ic_aleatoire_actif else R.drawable.ic_aleatoire)
            .setDisplayName(if (a) "Lecture dans l’ordre" else "Lecture aléatoire").setSessionCommand(cmdAleatoire).build())
        return l.build()
    }
    private fun boutons() { if (::session.isInitialized) session.setCustomLayout(disposition()) }

    /** Clé de favori du titre en cours ; rien pour une radio. */
    private fun cleFavori(): String? = lecteur.currentMediaItem
        ?.takeIf { it.mediaMetadata.mediaType != MediaMetadata.MEDIA_TYPE_RADIO_STATION }?.let { Favoris.cle(it.mediaId) }

    private fun relireFavori() {
        val cle = cleFavori()
        if (favori != null) { favori = null; boutons() }
        if (cle == null) return
        portee.launch {
            val f = favoris.est(cle)
            if (cleFavori() == cle && f != favori) { favori = f; boutons() }
        }
    }

    private suspend fun basculerFavori(): Boolean {
        val cle = cleFavori() ?: return false
        val voulu = !(favori ?: return false)
        favori = voulu; boutons()                                   // le cœur répond tout de suite…
        val fait = favoris.changer(cle, voulu)
        if (!fait && cleFavori() == cle) { favori = !voulu; boutons() }     // … et revient si le serveur n'a pas suivi
        return fait
    }

    /**
     * La file en cours est téléchargée d'avance dans le cache (sur wifi : toute la file ; sur données mobiles : les 2 suivants).
     * Si le serveur ou le réseau coupe, la musique continue. Une nouvelle file remplace l'ancienne dans le cache.
     */
    private fun garderLaFile() {
        avance?.cancel()
        // dans l'ordre où les titres vont passer (l'aléatoire a le sien), en repartant du début une fois au bout
        val tl = lecteur.currentTimeline
        val indices = mutableListOf<Int>()
        var i = lecteur.currentMediaItemIndex
        while (!tl.isEmpty && i != C.INDEX_UNSET && indices.size < tl.windowCount) {
            indices += i
            i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_ALL, lecteur.shuffleModeEnabled)
        }
        val ordre = indices.mapNotNull { lecteur.getMediaItemAt(it).localConfiguration?.uri }
            .filter { it.scheme == "http" || it.scheme == "https" }
            .filter { relais.serveur.isNotBlank() && it.toString().startsWith(relais.serveur) && !it.path.orEmpty().startsWith("/api/radios") }.distinct()
        if (ordre.isEmpty()) return
        val cles = ordre.map(::cleCache).toSet()
        val c = cache(this)
        (gardees - cles).forEach { k -> runCatching { c.removeResource(k) } }     // la file d'avant laisse la place
        gardees = cles
        val wifi = !(getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered ?: true)
        val aGarder = if (wifi) ordre.take(200) else ordre.take(3)
        avance = portee.launch(Dispatchers.IO) {
            for (u in aGarder) {
                if (!isActive) break
                runCatching {
                    val spec = DataSpec.Builder().setUri(u).setKey(cleCache(u)).build()
                    CacheWriter(cacheFactory.createDataSourceForDownloading(), spec, null, null).cache()
                }
            }
        }
    }

    // ---------------------------------------------------------------- fondu enchaîné
    /** Pas de fondu entre deux titres qui se suivent sur un même album (albums enchaînés, concerts), ni pour une radio. */
    private fun doitFondre(a: MediaItem, b: MediaItem): Boolean {
        val ma = a.mediaMetadata; val mb = b.mediaMetadata
        if (a.mediaId == b.mediaId || ma.mediaType == MediaMetadata.MEDIA_TYPE_RADIO_STATION || mb.mediaType == MediaMetadata.MEDIA_TYPE_RADIO_STATION) return false
        val memeAlbum = ma.albumTitle != null && ma.albumTitle.toString() == mb.albumTitle?.toString() &&
            (ma.extras?.getString("albumId") ?: "") == (mb.extras?.getString("albumId") ?: "")
        val ta = ma.trackNumber; val tb = mb.trackNumber
        return !(!lecteur.shuffleModeEnabled && memeAlbum && ta != null && tb != null && tb == ta + 1)
    }

    private fun surveillerFondu() {
        if (enFondu) { avancerFondu(); return }
        val s = biblio.reglages.fondu
        val cur = lecteur.currentMediaItem
        if (s <= 0 || cur == null || !lecteur.isPlaying || lecteur.repeatMode == Player.REPEAT_MODE_ONE || !lecteur.hasNextMediaItem()) { annulerFondu(); return }
        val d = lecteur.duration
        if (d == C.TIME_UNSET || d < s * 3000L || fonduSaute == cur.mediaId) return
        val suivant = lecteur.getMediaItemAt(lecteur.nextMediaItemIndex)
        if (!doitFondre(cur, suivant)) return
        val debut = d - s * 1000L
        val pos = lecteur.currentPosition
        if (pos < debut - 5000) { annulerFondu(); return }
        if (fonduPrepare != cur.mediaId) {
            queue.setMediaItem(cur, debut); queue.volume = 0f; queue.playWhenReady = false; queue.prepare()
            fonduPrepare = cur.mediaId
        }
        if (pos < debut) return
        if (pos - debut > 400 || queue.playbackState != Player.STATE_READY) {
            if (pos - debut > 400) { fonduSaute = cur.mediaId; annulerFondu() }   // trop tard (fin pas encore chargée) : enchaînement normal
            return
        }
        // c'est parti : la fin du titre continue sur le deuxième lecteur, le principal passe au suivant et monte
        fonduVolume = lecteur.volume
        queue.volume = fonduVolume
        queue.play()
        enFondu = true; fonduDebut = SystemClock.elapsedRealtime(); fonduDuree = s * 1000L
        ecouteFinie(cur)
        lecteur.volume = 0f
        notreSaut = true
        lecteur.seekToNextMediaItem()
    }

    private fun avancerFondu() {
        val x = ((SystemClock.elapsedRealtime() - fonduDebut).toFloat() / fonduDuree).coerceIn(0f, 1f)
        lecteur.volume = fonduVolume * sin(x * PI / 2).toFloat()
        queue.volume = fonduVolume * cos(x * PI / 2).toFloat()
        if (x >= 1f) finirFondu()
    }

    private fun finirFondu() {
        if (enFondu) lecteur.volume = fonduVolume
        enFondu = false
        fonduPrepare = null
        queue.stop(); queue.clearMediaItems()
    }

    private fun annulerFondu() {
        if (enFondu) finirFondu()
        else if (fonduPrepare != null) { fonduPrepare = null; queue.stop(); queue.clearMediaItems() }
    }

    /** Le titre qui s'éteint compte comme écouté (sans fondu, c'est la fin normale du titre qui le note). */
    private fun ecouteFinie(item: MediaItem) {
        if (!biblio.reglages.serveurConfigure || item.mediaMetadata.mediaType == MediaMetadata.MEDIA_TYPE_RADIO_STATION) return
        val id = item.mediaId
        val sid = when {
            id.startsWith("srv:t:") -> id.removePrefix("srv:t:")
            id.startsWith("app:") && !id.startsWith("app:tel-") -> id.removePrefix("app:")
            else -> null
        } ?: return
        portee.launch { biblio.serveur.ecoute(sid) }
    }

    override fun onGetSession(controleur: MediaSession.ControllerInfo): MediaLibrarySession = session

    override fun onTaskRemoved(rootIntent: Intent?) {
        if (!lecteur.playWhenReady || lecteur.mediaItemCount == 0) stopSelf()
    }

    override fun onDestroy() {
        avance?.cancel()
        portee.cancel()
        session.release()
        lecteur.release()
        queue.release()
        super.onDestroy()
    }

    /** Remplace la pochette du titre en cours par la pochette habillée du skin (Auto, écran verrouillé…). */
    private fun habiller(item: MediaItem) {
        val m = item.mediaMetadata
        val skin = biblio.reglages.skin
        skinPose = skin
        if (m.extras?.getString("habille") == skin) return
        portee.launch {
            val brute = Pochettes.charger(this@ServiceLecture, m.extras?.getString("pochette"), 600)
                ?: Pochettes.charger(this@ServiceLecture, m.extras?.getString("image"), 600)
            val img = Pochettes.habiller(brute, m.title?.toString() ?: "", m.artist?.toString() ?: "", skin)
            val octets = kotlinx.coroutines.withContext(Dispatchers.Default) { Pochettes.enOctets(img) }
            val i = lecteur.currentMediaItemIndex
            if (i < 0 || i >= lecteur.mediaItemCount || lecteur.getMediaItemAt(i).mediaId != item.mediaId) return@launch
            val actuel = lecteur.getMediaItemAt(i)
            val extras = Bundle(actuel.mediaMetadata.extras ?: Bundle()).apply { putString("habille", skin) }
            lecteur.replaceMediaItem(i, actuel.buildUpon().setMediaMetadata(actuel.mediaMetadata.buildUpon()
                .setArtworkData(octets, MediaMetadata.PICTURE_TYPE_FRONT_COVER).setArtworkUri(null).setExtras(extras).build()).build())
        }
    }

    /** Une file venue d'ailleurs que la page (Android Auto, assistant vocal) : marquée pour que la page la reconnaisse. */
    private fun marquer(items: List<MediaItem>): List<MediaItem> {
        val cle = "auto-${System.currentTimeMillis()}"
        return items.map { it.buildUpon().setMediaMetadata(it.mediaMetadata.buildUpon()
            .setExtras(Bundle(it.mediaMetadata.extras ?: Bundle()).apply { putString("cle", cle) }).build()).build() }
    }

    private suspend fun resoudre(items: List<MediaItem>): List<MediaItem> {
        val res = mutableListOf<MediaItem>()
        for (it in items) {
            // titre envoyé par la page : l'adresse du son est déjà là
            val u = it.requestMetadata.mediaUri
            // l'adresse (avec le jeton) passe dans localConfiguration, qui ne sort jamais du processus ;
            // la demande qui la portait est vidée pour ne pas être renvoyée aux applis branchées sur la session
            if (u != null) { res += it.buildUpon().setUri(u).setRequestMetadata(MediaItem.RequestMetadata.EMPTY).build(); continue }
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

    private fun dePage(items: List<MediaItem>) = items.isNotEmpty() && items.all { it.requestMetadata.mediaUri != null }

    private inner class Rappels : MediaLibrarySession.Callback {
        // audit sécurité du 03/12 : sans ce filtre, n'importe quelle appli du téléphone pouvait parcourir la bibliothèque
        // (et lire les adresses du serveur) ou faire jouer n'importe quoi
        // Montres et applis compagnon qui ne sont pas dans la liste (Galaxy Watch, Huawei, Garmin, Amazfit, Xiaomi…) :
        // on les accepte en télécommande seulement — lecture/pause, piste suivante/précédente, titre en cours —
        // sans parcours de la bibliothèque ni « joue ce que je te donne » (le but du filtre du 03/12 est gardé).
        override fun onConnect(s: MediaSession, c: MediaSession.ControllerInfo): MediaSession.ConnectionResult =
            if (c.packageName == packageName || c.isTrusted || c.packageName in CONTROLEURS_ADMIS)
                MediaSession.ConnectionResult.AcceptedResultBuilder(s)
                    .setAvailableSessionCommands(MediaSession.ConnectionResult.DEFAULT_SESSION_AND_LIBRARY_COMMANDS.buildUpon()
                        .add(cmdFavori).add(cmdAleatoire).build()).build()
            else MediaSession.ConnectionResult.AcceptedResultBuilder(s)
                .setAvailablePlayerCommands(TELECOMMANDE)
                .setAvailableSessionCommands(SessionCommands.EMPTY)
                .build()

        override fun onCustomCommand(s: MediaSession, c: MediaSession.ControllerInfo, commande: SessionCommand, args: Bundle): ListenableFuture<SessionResult> =
            portee.future {
                val fait = when (commande.customAction) {
                    cmdFavori.customAction -> basculerFavori()
                    cmdAleatoire.customAction -> { lecteur.shuffleModeEnabled = !lecteur.shuffleModeEnabled; true }
                    else -> false
                }
                SessionResult(if (fait) SessionResult.RESULT_SUCCESS else SessionError.ERROR_NOT_SUPPORTED)
            }

        override fun onGetLibraryRoot(s: MediaLibrarySession, b: MediaSession.ControllerInfo, p: LibraryParams?): ListenableFuture<LibraryResult<MediaItem>> =
            com.google.common.util.concurrent.Futures.immediateFuture(LibraryResult.ofItem(biblio.dossier(Bibliotheque.RACINE, "SonoWalk"),
                LibraryParams.Builder().setExtras(Bibliotheque.affichage(grille = false)).build()))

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
            portee.future { (if (dePage(items)) resoudre(items) else marquer(resoudre(items))).toMutableList() }

        // Un titre touché dans Android Auto : on lit toute la liste où il se trouvait (l'album, la playlist, le mix)
        override fun onSetMediaItems(s: MediaSession, c: MediaSession.ControllerInfo, items: MutableList<MediaItem>, index: Int, position: Long):
            ListenableFuture<MediaSession.MediaItemsWithStartPosition> = portee.future {
            if (dePage(items)) return@future MediaSession.MediaItemsWithStartPosition(resoudre(items), index.coerceAtLeast(0), position)
            if (items.size == 1 && items[0].mediaId.isNotEmpty()) {
                val id = items[0].mediaId
                val liste = dernieresListes.values.lastOrNull { l -> l.any { it.mediaId == id } && l.all { it.mediaMetadata.isPlayable == true } }
                if (liste != null) {
                    val prets = marquer(liste.mapNotNull(biblio::pret))
                    return@future MediaSession.MediaItemsWithStartPosition(prets, prets.indexOfFirst { it.mediaId == id }.coerceAtLeast(0), position)
                }
            }
            MediaSession.MediaItemsWithStartPosition(marquer(resoudre(items)), index.coerceAtLeast(0), position)
        }
    }
}

/** Un seul cache pour toute l'appli (2 Go au plus, les plus anciens morceaux partent d'abord). */
@UnstableApi
private var cacheUnique: SimpleCache? = null
@UnstableApi
@Synchronized
fun cache(context: Context): SimpleCache = cacheUnique ?: SimpleCache(java.io.File(context.cacheDir, "musique"),
    LeastRecentlyUsedCacheEvictor(2L * 1024 * 1024 * 1024), StandaloneDatabaseProvider(context)).also { cacheUnique = it }

/** Même morceau = même clé, quel que soit le jeton de connexion dans l'adresse. */
fun cleCache(u: Uri): String {
    val garder = (u.queryParameterNames - setOf("u", "t", "s", "v", "c", "f", "_")).sorted()
    return u.path + "?" + garder.joinToString("&") { "$it=${u.getQueryParameter(it)}" }
}
