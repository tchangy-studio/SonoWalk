package studio.tchangy.sonowalk

import android.Manifest
import android.annotation.SuppressLint
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.common.util.concurrent.MoreExecutors
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.json.JSONObject

/**
 * L'appli : la page SonoWalk (livrée dans l'APK) dans un WebView plein écran,
 * le son joué par ServiceLecture (Media3), relié à la page par le Pont.
 */
class MainActivity : ComponentActivity() {
    lateinit var web: WebView
    private lateinit var racine: FrameLayout
    val locale by lazy { Locale(applicationContext) }
    val achats by lazy { Achats(applicationContext) }
    val relais by lazy { Relais(applicationContext, locale, achats) }
    val portee = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    val principal = Handler(Looper.getMainLooper())
    val empreinte by lazy { Empreinte(this) }
    var controleur: MediaController? = null
        private set

    // ---------- état du lecteur lu par la page (4 fois par seconde) ----------
    @Volatile var etat: String = """{"pos":0,"dur":0,"joue":false,"index":-1,"cle":"","n":0,"fin":0,"err":0,"fini":false}"""
    private var fin = 0; private var finId = ""
    private var err = 0; private var errMsg = ""
    private var idCourant = ""
    private val horloge = object : Runnable {
        override fun run() { photographier(); principal.postDelayed(this, 200) }
    }

    // ---------- autorisations et choix de fichier ----------
    private var attentePermission: CompletableDeferred<Boolean>? = null
    private val demande = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        attentePermission?.complete(aLaMusique()); attentePermission = null
    }
    private var attenteFichier: ValueCallback<Array<Uri>>? = null
    private val choixFichier = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { r ->
        attenteFichier?.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(r.resultCode, r.data))
        attenteFichier = null
    }

    private val permMusique get() = if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_AUDIO else Manifest.permission.READ_EXTERNAL_STORAGE
    fun aLaMusique() = ContextCompat.checkSelfPermission(this, permMusique) == PackageManager.PERMISSION_GRANTED

    suspend fun demanderMusique(): Boolean {
        if (aLaMusique()) return true
        val d = CompletableDeferred<Boolean>()
        attentePermission = d
        val l = mutableListOf(permMusique)
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            l += Manifest.permission.POST_NOTIFICATIONS
        demande.launch(l.toTypedArray())
        return d.await()
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        racine = FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#F6F3EE")) }
        web = WebView(this)
        racine.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(racine)
        // la page reste dans la zone utile (sous la barre d'état, au-dessus des boutons et du clavier)
        ViewCompat.setOnApplyWindowInsetsListener(racine) { v, i ->
            val b = i.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            val clavier = i.getInsets(WindowInsetsCompat.Type.ime())
            v.setPadding(b.left, b.top, b.right, maxOf(b.bottom, clavier.bottom))
            WindowInsetsCompat.CONSUMED
        }
        barres("#F6F3EE", true)

        WebView.setWebContentsDebuggingEnabled((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = false
            allowContentAccess = false
            textZoom = 100
            setSupportZoom(false)
            builtInZoomControls = false
        }
        web.setBackgroundColor(Color.TRANSPARENT)
        web.addJavascriptInterface(Pont(this), "SonoWalkAndroid")
        web.webViewClient = object : WebViewClient() {
            override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse? = relais.intercepter(r)
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                if (r.url.host == Relais.HOTE && !r.url.path.orEmpty().startsWith("/telecharger/")) return false
                val u = if (r.url.host == Relais.HOTE) Uri.parse(relais.serveur + r.url.path) else r.url
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, u)) }
                return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(v: WebView, cb: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean {
                attenteFichier?.onReceiveValue(null)
                attenteFichier = cb
                return runCatching { choixFichier.launch(p.createIntent()); true }.getOrElse { attenteFichier = null; false }
            }
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (web.canGoBack()) web.goBack() else moveTaskToBack(true) }
        })

        val f = MediaController.Builder(this, SessionToken(this, ComponentName(this, ServiceLecture::class.java))).buildAsync()
        f.addListener({
            controleur = runCatching { f.get() }.getOrNull()
            controleur?.addListener(ecouteur)
            idCourant = controleur?.currentMediaItem?.mediaId ?: ""
        }, MoreExecutors.directExecutor())

        if (savedInstanceState == null) web.loadUrl("${Relais.ORIGINE}/index.html") else web.restoreState(savedInstanceState)
    }

    override fun onSaveInstanceState(outState: Bundle) { super.onSaveInstanceState(outState); web.saveState(outState) }
    override fun onStart() { super.onStart(); principal.post(horloge) }
    override fun onStop() { principal.removeCallbacks(horloge); super.onStop() }

    override fun onDestroy() {
        principal.removeCallbacks(horloge)
        controleur?.release()
        portee.cancel()
        web.destroy()
        super.onDestroy()
    }

    private val ecouteur = object : Player.Listener {
        override fun onMediaItemTransition(item: MediaItem?, raison: Int) {
            if (raison == Player.MEDIA_ITEM_TRANSITION_REASON_AUTO && idCourant.isNotEmpty()) { fin++; finId = idCourant }
            idCourant = item?.mediaId ?: ""
        }
        override fun onPlaybackStateChanged(s: Int) {
            if (s == Player.STATE_ENDED && idCourant.isNotEmpty()) { fin++; finId = idCourant }
        }
        override fun onPlayerError(e: PlaybackException) {
            err++
            errMsg = "« ${controleur?.currentMediaItem?.mediaMetadata?.title ?: "Ce titre"} » illisible : on passe au suivant"
        }
    }

    private fun photographier() {
        val c = controleur ?: return
        val item = c.currentMediaItem
        val cle = item?.mediaMetadata?.extras?.getString("cle") ?: ""
        val dur = c.duration.takeIf { it != C.TIME_UNSET && it > 0 } ?: 0
        etat = JSONObject().put("pos", c.currentPosition).put("dur", dur)
            .put("joue", c.playWhenReady && c.playbackState != Player.STATE_ENDED && c.mediaItemCount > 0)
            .put("index", if (c.mediaItemCount > 0) c.currentMediaItemIndex else -1).put("cle", cle).put("n", c.mediaItemCount)
            .put("fin", fin).put("finId", finId.removePrefix("app:")).put("err", err).put("errMsg", errMsg)
            .put("fini", c.playbackState == Player.STATE_ENDED).put("alea", c.shuffleModeEnabled).toString()
    }

    /** Couleur des barres d'Android, accordée au thème de la page. */
    fun barres(couleur: String, clair: Boolean) {
        val c = runCatching { Color.parseColor(couleur) }.getOrDefault(Color.parseColor("#F6F3EE"))
        racine.setBackgroundColor(c)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            isAppearanceLightStatusBars = clair
            isAppearanceLightNavigationBars = clair
        }
        if (Build.VERSION.SDK_INT < 35) {
            @Suppress("DEPRECATION") window.statusBarColor = Color.TRANSPARENT
            @Suppress("DEPRECATION") window.navigationBarColor = Color.TRANSPARENT
        }
    }

    /** Réponse à un appel asynchrone de la page. */
    fun repondre(id: Int, json: String) {
        principal.post { web.evaluateJavascript("window.__natif && window.__natif.r($id, ${JSONObject.quote(json)})", null) }
    }
}
