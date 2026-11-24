package studio.tchangy.sonowalk

import android.Manifest
import android.content.ComponentName
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.media3.common.MediaItem
import androidx.media3.common.Player
import androidx.media3.session.MediaController
import androidx.media3.session.SessionToken
import com.google.common.util.concurrent.MoreExecutors
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

private val Creme = Color(0xFFF6F3EE)
private val Encre = Color(0xFF17161A)
private val Orange = Color(0xFFFF8A3D)
private val Discret = Color(0xFF6B6760)

class MainActivity : ComponentActivity() {
    private var controleur by mutableStateOf<MediaController?>(null)
    private var permis by mutableStateOf(false)

    private val demande = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r -> permis = r.values.any { it } || aLaPermission() }

    private fun aLaPermission() = ContextCompat.checkSelfPermission(this,
        if (Build.VERSION.SDK_INT >= 33) Manifest.permission.READ_MEDIA_AUDIO else Manifest.permission.READ_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        permis = aLaPermission()
        if (!permis) demande.launch(if (Build.VERSION.SDK_INT >= 33) arrayOf(Manifest.permission.READ_MEDIA_AUDIO, Manifest.permission.POST_NOTIFICATIONS)
            else arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE))
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Encre, secondary = Orange, background = Creme, surface = Color.White)) {
                Surface(Modifier.fillMaxSize(), color = Creme) { Appli(controleur, permis) }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        val f = MediaController.Builder(this, SessionToken(this, ComponentName(this, ServiceLecture::class.java))).buildAsync()
        f.addListener({ controleur = runCatching { f.get() }.getOrNull() }, MoreExecutors.directExecutor())
    }

    override fun onStop() {
        controleur?.release(); controleur = null
        super.onStop()
    }
}

// ---------------------------------------------------------------------------------------------- état de lecture
class EtatLecture(private val c: MediaController) {
    var item by mutableStateOf(c.currentMediaItem)
    var enLecture by mutableStateOf(c.isPlaying)
    var aleatoire by mutableStateOf(c.shuffleModeEnabled)
    var repetition by mutableIntStateOf(c.repeatMode)
    val ecouteur = object : Player.Listener {
        override fun onEvents(p: Player, e: Player.Events) {
            item = p.currentMediaItem; enLecture = p.isPlaying; aleatoire = p.shuffleModeEnabled; repetition = p.repeatMode
        }
    }
    init { c.addListener(ecouteur) }
}

sealed class Ecran {
    data object Accueil : Ecran()
    data class DetailAlbum(val album: Album) : Ecran()
    data object Lecteur : Ecran()
    data object Reglages : Ecran()
}

@Composable
fun Appli(controleur: MediaController?, permis: Boolean) {
    val ctx = LocalContext.current
    val biblio = remember { Bibliotheque(ctx) }
    var ecran by remember { mutableStateOf<Ecran>(Ecran.Accueil) }
    val pile = remember { mutableStateListOf<Ecran>() }
    fun aller(e: Ecran) { pile.add(ecran); ecran = e }
    fun retour() { ecran = pile.removeLastOrNull() ?: Ecran.Accueil }
    BackHandler(enabled = pile.isNotEmpty()) { retour() }
    val etat = remember(controleur) { controleur?.let { EtatLecture(it) } }

    fun lire(titres: List<Titre>, index: Int) {
        val c = controleur ?: return
        c.setMediaItems(titres.map(biblio::element), index, 0)
        c.prepare(); c.play()
        aller(Ecran.Lecteur)
    }

    Column(Modifier.fillMaxSize().systemBarsPadding()) {
        Box(Modifier.weight(1f)) {
            when (val e = ecran) {
                Ecran.Accueil -> Accueil(biblio, permis, ::lire, { aller(Ecran.DetailAlbum(it)) }, { aller(Ecran.Reglages) })
                is Ecran.DetailAlbum -> DetailAlbum(biblio, e.album, ::lire, ::retour)
                Ecran.Lecteur -> Lecteur(controleur, etat, biblio, ::retour)
                Ecran.Reglages -> EcranReglages(biblio, ::retour)
            }
        }
        if (ecran != Ecran.Lecteur && etat?.item != null) MiniLecteur(controleur!!, etat) { aller(Ecran.Lecteur) }
    }
}

@Composable
fun Pochette(cle: String?, nom: String, modifier: Modifier = Modifier, taille: Int = 300) {
    val ctx = LocalContext.current
    val b by produceState<Bitmap?>(null, cle) { value = Pochettes.charger(ctx, cle, taille) ?: Pochettes.vide(nom, taille) }
    Box(modifier.clip(RoundedCornerShape(12.dp)).background(Color(0xFFE5E0D8))) {
        b?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop) }
    }
}

// ---------------------------------------------------------------------------------------------- accueil
@Composable
fun Accueil(biblio: Bibliotheque, permis: Boolean, lire: (List<Titre>, Int) -> Unit, ouvrir: (Album) -> Unit, reglages: () -> Unit) {
    var source by rememberSaveable { mutableStateOf(if (!permis && biblio.reglages.serveurConfigure) Source.SERVEUR else Source.TELEPHONE) }
    var tri by rememberSaveable { mutableStateOf("recents") }
    var recherche by rememberSaveable { mutableStateOf("") }
    var albums by remember { mutableStateOf<List<Album>?>(null) }
    var erreur by remember { mutableStateOf<String?>(null) }
    val portee = rememberCoroutineScope()
    LaunchedEffect(source, tri, recherche, permis) {
        albums = null; erreur = null
        delay(if (recherche.isBlank()) 0 else 350)
        albums = runCatching {
            when {
                source == Source.TELEPHONE && recherche.isNotBlank() -> biblio.telephone.recherche(recherche).first
                source == Source.TELEPHONE -> biblio.telephone.albums(tri)
                !biblio.reglages.serveurConfigure -> emptyList()
                recherche.isNotBlank() -> biblio.serveur.recherche(recherche).first
                else -> biblio.serveur.albums(mapOf("recents" to "newest", "az" to "alphabeticalByName", "frequent" to "frequent")[tri] ?: "newest", 120)
            }
        }.onFailure { erreur = it.message }.getOrDefault(emptyList())
    }
    Column(Modifier.padding(horizontal = 16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 12.dp)) {
            Text("SonoWalk", fontSize = 28.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            TextButton(onClick = reglages) { Text("Réglages") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Source.entries.forEach { s ->
                FilterChip(selected = source == s, onClick = { source = s; if (s == Source.TELEPHONE && tri == "frequent") tri = "recents" },
                    label = { Text(if (s == Source.SERVEUR) biblio.reglages.profilNom.ifBlank { "Serveur" } else s.nom) })
            }
        }
        OutlinedTextField(recherche, { recherche = it }, Modifier.fillMaxWidth().padding(vertical = 8.dp), placeholder = { Text("Artiste, album, titre…") }, singleLine = true)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            val tris = if (source == Source.SERVEUR) listOf("recents" to "Récents", "az" to "A → Z", "frequent" to "Écoutés") else listOf("recents" to "Récents", "az" to "A → Z")
            tris.forEach { (k, n) -> FilterChip(selected = tri == k, onClick = { tri = k }, label = { Text(n) }) }
            Spacer(Modifier.weight(1f))
            Button(onClick = {
                portee.launch {
                    val t = runCatching { if (source == Source.TELEPHONE) biblio.telephone.aleatoire(50) else biblio.serveur.aleatoire(50) }.getOrDefault(emptyList())
                    if (t.isNotEmpty()) lire(t, 0)
                }
            }, colors = ButtonDefaults.buttonColors(containerColor = Orange)) { Text("Mix") }
        }
        when {
            source == Source.TELEPHONE && !permis -> Info("Autorise SonoWalk à lire la musique du téléphone (Paramètres Android → Applis → SonoWalk → Autorisations).")
            source == Source.SERVEUR && !biblio.reglages.serveurConfigure -> Info("Aucun serveur : c'est optionnel. Dans Réglages, tu peux relier un serveur SonoWalk, Navidrome ou Subsonic.")
            erreur != null -> Info("Serveur injoignable : $erreur")
            albums == null -> Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            albums!!.isEmpty() -> Info(if (recherche.isBlank()) "Aucun album trouvé." else "Rien trouvé.")
            else -> LazyVerticalGrid(GridCells.Adaptive(150.dp), Modifier.fillMaxSize().padding(top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                items(albums!!, key = { "${it.source}:${it.id}" }) { a ->
                    Column(Modifier.clickable { ouvrir(a) }) {
                        Pochette(a.pochette, a.nom, Modifier.fillMaxWidth().aspectRatio(1f))
                        Text(a.nom, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 6.dp))
                        Text(a.artiste, color = Discret, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}

@Composable
fun Info(t: String) = Text(t, color = Discret, modifier = Modifier.padding(vertical = 24.dp))

// ---------------------------------------------------------------------------------------------- album
@Composable
fun DetailAlbum(biblio: Bibliotheque, album: Album, lire: (List<Titre>, Int) -> Unit, retour: () -> Unit) {
    val titres by produceState<List<Titre>?>(null, album) {
        value = runCatching { if (album.source == Source.TELEPHONE) biblio.telephone.album(album.id).second else biblio.serveur.album(album.id).second }.getOrDefault(emptyList())
    }
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        item {
            TextButton(onClick = retour) { Text("‹ Retour") }
            Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                Pochette(album.pochette, album.nom, Modifier.fillMaxWidth(.75f).aspectRatio(1f), 600)
            }
        }
        item {
            Text(album.nom, fontSize = 24.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 12.dp))
            Text(listOfNotNull(album.artiste, album.annee?.toString()).joinToString(" · "), color = Discret)
            Button(onClick = { titres?.let { if (it.isNotEmpty()) lire(it, 0) } }, Modifier.padding(vertical = 12.dp)) { Text("Tout lire") }
        }
        if (titres == null) item { CircularProgressIndicator() }
        itemsIndexed(titres ?: emptyList()) { i, t ->
            Row(Modifier.fillMaxWidth().clickable { lire(titres!!, i) }.padding(vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("${t.piste ?: (i + 1)}. ${t.titre}", Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(duree(t.duree), color = Discret, fontSize = 13.sp)
            }
            HorizontalDivider()
        }
    }
}

fun duree(s: Long) = if (s <= 0) "" else "%d:%02d".format(s / 60, s % 60)

// ---------------------------------------------------------------------------------------------- lecteur
@Composable
fun MiniLecteur(c: MediaController, e: EtatLecture, ouvrir: () -> Unit) {
    val m = e.item?.mediaMetadata ?: return
    Row(Modifier.fillMaxWidth().background(Color.White).clickable(onClick = ouvrir).padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Pochette(m.extras?.getString("pochette"), m.albumTitle?.toString() ?: "", Modifier.size(44.dp), 100)
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(m.title?.toString() ?: "", fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(m.artist?.toString() ?: "", color = Discret, fontSize = 13.sp, maxLines = 1)
        }
        TextButton(onClick = { if (e.enLecture) c.pause() else c.play() }) { Text(if (e.enLecture) "❚❚" else "▶", fontSize = 20.sp) }
    }
}

@Composable
fun Lecteur(c: MediaController?, e: EtatLecture?, biblio: Bibliotheque, retour: () -> Unit) {
    val ctx = LocalContext.current
    if (c == null || e == null) { Info("Connexion au lecteur…"); return }
    val m = e.item?.mediaMetadata
    var position by remember { mutableLongStateOf(0L) }
    var total by remember { mutableLongStateOf(0L) }
    LaunchedEffect(c) { while (true) { position = c.currentPosition; total = c.duration.coerceAtLeast(0); delay(500) } }
    val habillee by produceState<Bitmap?>(null, e.item?.mediaId, biblio.reglages.skin) {
        value = m?.let { Pochettes.habiller(Pochettes.charger(ctx, it.extras?.getString("pochette"), 600), it.title?.toString() ?: "", it.artist?.toString() ?: "", biblio.reglages.skin) }
    }
    Column(Modifier.fillMaxSize().padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Row(Modifier.fillMaxWidth()) { TextButton(onClick = retour) { Text("‹ Retour") } }
        Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(16.dp)).background(Encre)) {
            habillee?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize()) }
        }
        Text(m?.title?.toString() ?: "Rien en lecture", fontSize = 22.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 16.dp))
        Text(listOfNotNull(m?.artist, m?.albumTitle).joinToString(" — "), color = Discret, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Slider(value = if (total > 0) position.toFloat() / total else 0f, onValueChange = { if (total > 0) c.seekTo((it * total).toLong()) }, Modifier.padding(top = 12.dp))
        Row(Modifier.fillMaxWidth()) {
            Text(duree(position / 1000), color = Discret, fontSize = 12.sp); Spacer(Modifier.weight(1f)); Text(duree(total / 1000), color = Discret, fontSize = 12.sp)
        }
        Row(Modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalArrangement = Arrangement.SpaceEvenly, verticalAlignment = Alignment.CenterVertically) {
            Bouton(if (e.aleatoire) "⤮ ✓" else "⤮") { c.shuffleModeEnabled = !c.shuffleModeEnabled }
            Bouton("⏮") { c.seekToPreviousMediaItem() }
            Box(Modifier.size(72.dp).clip(CircleShape).background(Orange).clickable { if (e.enLecture) c.pause() else c.play() }, contentAlignment = Alignment.Center) {
                Text(if (e.enLecture) "❚❚" else "▶", fontSize = 28.sp, color = Encre)
            }
            Bouton("⏭") { c.seekToNextMediaItem() }
            Bouton(when (e.repetition) { Player.REPEAT_MODE_ALL -> "🔁"; Player.REPEAT_MODE_ONE -> "🔂"; else -> "↻" }) {
                c.repeatMode = when (c.repeatMode) { Player.REPEAT_MODE_OFF -> Player.REPEAT_MODE_ALL; Player.REPEAT_MODE_ALL -> Player.REPEAT_MODE_ONE; else -> Player.REPEAT_MODE_OFF }
            }
        }
        Text("File d'attente", fontWeight = FontWeight.SemiBold, modifier = Modifier.fillMaxWidth())
        val file = remember(e.item) { (0 until c.mediaItemCount).map { c.getMediaItemAt(it) } }
        LazyColumn(Modifier.fillMaxWidth().weight(1f)) {
            itemsIndexed(file) { i, it ->
                Text("${i + 1}. ${it.mediaMetadata.artist ?: ""} – ${it.mediaMetadata.title ?: ""}",
                    fontWeight = if (i == c.currentMediaItemIndex) FontWeight.Bold else FontWeight.Normal, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.fillMaxWidth().clickable { c.seekTo(i, 0) }.padding(vertical = 8.dp))
            }
        }
    }
}

@Composable
fun Bouton(t: String, action: () -> Unit) = TextButton(onClick = action) { Text(t, fontSize = 24.sp, color = Encre) }

// ---------------------------------------------------------------------------------------------- réglages
private val SKINS = listOf("retro-99" to "Rétro 99", "platine" to "Platine 2005", "chrome-liquide" to "Chrome liquide", "aucun" to "Pochette seule")
private val IMAGES = listOf("❤️", "⭐", "☀️", "🌙", "☁️", "🌸", "🌲", "🐟", "🏠")

@Composable
fun EcranReglages(biblio: Bibliotheque, retour: () -> Unit) {
    val r = biblio.reglages
    val portee = rememberCoroutineScope()
    var skin by remember { mutableStateOf(r.skin) }
    var type by remember { mutableStateOf(r.serveurType ?: "aucun") }
    var url by remember { mutableStateOf(r.serveurUrl.ifBlank { "https://" }) }
    var utilisateur by remember { mutableStateOf(if (r.serveurType == "subsonic") r.utilisateur else "") }
    var mdp by remember { mutableStateOf("") }
    var message by remember { mutableStateOf<String?>(null) }
    var profils by remember { mutableStateOf<List<ServeurSonoWalk.Profil>>(emptyList()) }
    var choisi by remember { mutableStateOf<ServeurSonoWalk.Profil?>(null) }
    var relie by remember { mutableStateOf(r.serveurConfigure) }

    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { TextButton(onClick = retour) { Text("‹ Retour") }; Text("Réglages", fontSize = 26.sp, fontWeight = FontWeight.Bold) }
        item {
            Text("Skin (pochette dans la voiture, l'écran verrouillé et le lecteur)", fontWeight = FontWeight.SemiBold)
            SKINS.forEach { (id, nom) ->
                Row(Modifier.fillMaxWidth().clickable { skin = id; r.skin = id }, verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(skin == id, { skin = id; r.skin = id }); Text(nom)
                }
            }
        }
        item {
            HorizontalDivider()
            Text("Serveur (optionnel)", fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 8.dp))
            if (relie) Text("Relié : ${r.profilNom.ifBlank { r.utilisateur }} sur ${r.serveurUrl}", color = Discret)
            listOf("aucun" to "Aucun — seulement la musique du téléphone", "sonowalk" to "Serveur SonoWalk (profils de la maison)", "subsonic" to "Navidrome / Subsonic").forEach { (k, n) ->
                Row(Modifier.fillMaxWidth().clickable { type = k }, verticalAlignment = Alignment.CenterVertically) { RadioButton(type == k, { type = k }); Text(n) }
            }
        }
        if (type == "aucun" && relie) item { OutlinedButton(onClick = { r.oublierServeur(); relie = false; message = "Serveur oublié." }) { Text("Oublier le serveur") } }
        if (type != "aucun") item {
            OutlinedTextField(url, { url = it }, Modifier.fillMaxWidth(), label = { Text("Adresse (ex. https://sonowalk.home)") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
        }
        if (type == "subsonic") item {
            OutlinedTextField(utilisateur, { utilisateur = it }, Modifier.fillMaxWidth(), label = { Text("Utilisateur") }, singleLine = true)
            OutlinedTextField(mdp, { mdp = it }, Modifier.fillMaxWidth(), label = { Text("Mot de passe") }, singleLine = true, visualTransformation = PasswordVisualTransformation())
            Button(onClick = {
                portee.launch {
                    r.serveurType = "subsonic"; r.serveurUrl = url; r.utilisateur = utilisateur.trim(); r.motDePasse(mdp); r.profilNom = ""
                    mdp = ""
                    message = runCatching { Subsonic(r).appel("ping"); relie = true; "Serveur relié." }.getOrElse { r.oublierServeur(); relie = false; "Échec : ${it.message}" }
                }
            }, Modifier.padding(top = 8.dp)) { Text("Relier") }
        }
        if (type == "sonowalk") {
            item {
                Button(onClick = { portee.launch { profils = runCatching { ServeurSonoWalk.profils(url) }.onFailure { message = "Échec : ${it.message}" }.getOrDefault(emptyList()) } }) {
                    Text("Voir les profils")
                }
            }
            items(profils) { p ->
                Row(Modifier.fillMaxWidth().clickable { choisi = p }.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(36.dp).clip(CircleShape).background(runCatching { Color(android.graphics.Color.parseColor(p.couleur)) }.getOrDefault(Orange)), contentAlignment = Alignment.Center) {
                        Text(p.nom.take(1).uppercase(), fontWeight = FontWeight.Bold)
                    }
                    Text(p.nom, Modifier.padding(start = 12.dp))
                }
            }
        }
        message?.let { item { Text(it, color = Discret) } }
    }

    choisi?.let { p ->
        Connexion(p, onAnnuler = { choisi = null }) { pin, code ->
            portee.launch {
                message = runCatching {
                    val (u, t, s, sk) = ServeurSonoWalk.connexion(url, p.id, pin, code)
                    r.serveurType = "sonowalk"; r.serveurUrl = url; r.utilisateur = u; r.jeton = t; r.sel = s; r.profilNom = p.nom; r.skin = sk
                    skin = sk; relie = true; choisi = null
                    "Profil ${p.nom} relié."
                }.getOrElse { "Échec : ${it.message}" }
            }
        }
    }
}

@Composable
fun Connexion(p: ServeurSonoWalk.Profil, onAnnuler: () -> Unit, valider: (String?, List<Int>?) -> Unit) {
    var pin by remember { mutableStateOf("") }
    val code = remember { mutableStateListOf<Int>() }
    AlertDialog(onDismissRequest = onAnnuler, title = { Text(p.nom) },
        text = {
            when {
                p.type == "parent" -> OutlinedTextField(pin, { pin = it.filter(Char::isDigit).take(8) }, label = { Text("Code") }, singleLine = true,
                    visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
                p.codeImage -> Column {
                    Text("Touche tes 3 images secrètes (${code.size}/3)")
                    for (l in 0 until 3) Row {
                        for (k in 0 until 3) {
                            val i = l * 3 + k
                            TextButton(onClick = { if (code.size < 3) code.add(i); if (code.size == 3) valider(null, code.toList()) }) { Text(IMAGES[i], fontSize = 28.sp) }
                        }
                    }
                }
                else -> Text("Pas de code pour ce profil.")
            }
        },
        confirmButton = {
            if (!p.codeImage || p.type == "parent") TextButton(onClick = { valider(if (p.type == "parent") pin else null, null) }) { Text("Valider") }
        },
        dismissButton = { TextButton(onClick = onAnnuler) { Text("Annuler") } })
}
