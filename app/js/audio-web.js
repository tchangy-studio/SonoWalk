// SonoWalk — lecteur de la page web : deux éléments <audio> derrière une seule façade.
//  - le principal (crossorigin, branché sur Web Audio : égaliseur et spectre) pour tout ce qui passe par le serveur ;
//  - un second, sans Web Audio, pour les radios écoutées directement quand le serveur ne répond pas (hors de la maison) :
//    une radio sans en-têtes CORS ne peut pas passer par Web Audio (elle y serait muette).
// Une adresse « direct:… » part sur le second. Mêmes propriétés et événements qu'un <audio>.
// 17/12/2026 : sur Chrome Android, un <audio> branché sur Web Audio s'arrête dès que l'écran s'éteint ou qu'on change
// d'appli. En arrière-plan, la lecture passe donc sur le second élément (sans Web Audio : sans égaliseur ni spectre),
// à la même seconde, et revient sur le principal au retour à l'écran (basculer).
// 18/12/2026 : fondu enchaîné. Un troisième élément, lui aussi branché sur Web Audio (égaliseur, spectre), lance le titre
// suivant pendant que le premier s'éteint (courbes à puissance constante : pas de creux au milieu), puis les deux échangent
// leur rôle. Seulement à l'écran : en arrière-plan (élément de secours, sans Web Audio), les titres s'enchaînent comme avant.

/** Fondu entre ces deux titres ? Pas entre deux titres qui se suivent sur le même album (albums enchaînés, concerts). */
export function doitFondre(actuel, suivant, { aleatoire = false } = {}) {
  if (!actuel || !suivant || actuel === suivant || actuel.radio || suivant.radio) return false;
  const memeAlbum = actuel.album && suivant.album === actuel.album && (actuel.albumId ?? actuel.album) === (suivant.albumId ?? suivant.album);
  if (!aleatoire && memeAlbum && Number(suivant.track) === Number(actuel.track) + 1) return false;
  return true;
}
export function appliquerVitesse(elements, r) {
  const v = Number(r) > 0 ? Number(r) : 1;
  for (const el of elements) {
    if (!el) continue;
    el.preservesPitch = false; el.mozPreservesPitch = false; el.webkitPreservesPitch = false;
    el.defaultPlaybackRate = v;
    el.playbackRate = v;
  }
}
const EVENEMENTS = ['play', 'pause', 'playing', 'waiting', 'timeupdate', 'ended', 'loadedmetadata', 'durationchange',
  'error', 'canplay', 'seeking', 'seeked', 'volumechange'];

export class AudioWeb extends EventTarget {
  constructor(principal) {
    super();
    this.principal = principal;
    this.autre = new Audio();                     // pour le fondu enchaîné : branché lui aussi sur Web Audio
    this.autre.crossOrigin = principal.crossOrigin || 'anonymous';
    this.autre.preload = 'auto';
    this.gains = new Map();
    this.ctx = null;
    this.enFondu = null;
    this.secours = new Audio();
    this.secours.preload = 'none';
    this.actif = principal;
    this.estDirect = false;
    this.arriere = false;
    for (const nom of EVENEMENTS) {
      for (const el of [this.principal, this.autre, this.secours]) {
        el.addEventListener(nom, () => { if (el === this.actif) this.dispatchEvent(new Event(nom)); });
      }
    }
  }
  get element() { return this.principal; }      // pour Web Audio (sans brancher)
  /** Effet « slowed » / « nightcore » (18/12) : vitesse et hauteur changent ensemble, sur les trois éléments
   *  (defaultPlaybackRate : la vitesse survit au changement de titre). */
  set vitesse(r) { appliquerVitesse([this.principal, this.autre, this.secours], r); }
  /** Branche les deux éléments principaux sur Web Audio, chacun avec son volume de fondu. */
  brancher(ctx, entree) {
    for (const el of [this.principal, this.autre]) {
      const g = ctx.createGain();
      ctx.createMediaElementSource(el).connect(g).connect(entree);
      this.gains.set(el, g);
    }
    this.ctx = ctx;
  }
  peutFondre() { return !!this.ctx && !this.arriere && !this.estDirect && !this.enFondu && this.actif === this.principal && !this.principal.paused; }
  /** Lance l'adresse sur l'autre élément pendant que le titre en cours s'éteint, en `duree` secondes. */
  fondre(url, duree) {
    if (!this.peutFondre()) return false;
    const de = this.principal, vers = this.autre, ctx = this.ctx;
    const gDe = this.gains.get(de), gVers = this.gains.get(vers);
    const N = 64, sortie = new Float32Array(N), entree = new Float32Array(N);
    for (let i = 0; i < N; i++) { const x = i / (N - 1); sortie[i] = Math.cos(x * Math.PI / 2); entree[i] = Math.sin(x * Math.PI / 2); }
    gVers.gain.cancelScheduledValues(ctx.currentTime);
    gVers.gain.setValueAtTime(0, ctx.currentTime);
    vers.volume = de.volume;
    vers.src = url;
    this.principal = vers; this.autre = de; this.actif = vers;   // le nouveau titre devient le titre « en cours »
    const fin = () => {
      if (this.enFondu?.de !== de) return;
      clearTimeout(this.enFondu.minuterie);
      this.enFondu = null;
      de.pause(); de.removeAttribute('src'); de.load();
      gDe.gain.cancelScheduledValues(0); gDe.gain.value = 1;
      gVers.gain.cancelScheduledValues(0); gVers.gain.value = 1;
    };
    this.enFondu = { de, fin, minuterie: null };
    vers.play().then(() => {
      if (this.enFondu?.de !== de) return;
      const t = ctx.currentTime;
      gDe.gain.cancelScheduledValues(t); gVers.gain.cancelScheduledValues(t);
      gDe.gain.setValueCurveAtTime(sortie, t, duree);
      gVers.gain.setValueCurveAtTime(entree, t, duree);
      this.enFondu.minuterie = setTimeout(fin, duree * 1000 + 250);
    }).catch(() => fin());
    this.dispatchEvent(new Event('play'));
    return true;
  }
  /** Coupe un fondu en cours (titre changé, pause, arrière-plan) : seul le nouveau titre reste. */
  finirFondu() { this.enFondu?.fin(); }
  get src() { return this.actif.src; }
  set src(u) {
    this.finirFondu();
    const direct = typeof u === 'string' && u.startsWith('direct:');
    const cible = direct || this.arriere ? this.secours : this.principal;
    if (cible !== this.actif) {
      this.actif.pause();
      if (this.actif === this.secours) this.secours.removeAttribute('src');   // la radio directe s'arrête vraiment
      this.actif = cible;
    }
    this.estDirect = direct;
    cible.src = direct ? u.slice(7) : u;
  }
  basculer(arriere) {
    if (this.arriere === arriere) return;
    this.finirFondu();
    this.arriere = arriere;
    if (this.estDirect) return;                                   // radio directe : déjà sur le second élément
    const de = this.actif, vers = arriere ? this.secours : this.principal;
    if (de === vers) return;
    const url = de.getAttribute('src') ? de.src : '';
    const enLecture = !de.paused, pos = de.currentTime;
    this.actif = vers;                                            // les événements de l'ancien ne remontent plus
    if (!url) return;
    vers.preload = 'auto';                                         // le secours est en « none » : il ne chargeait rien
    if (vers.src !== url) vers.src = url;
    const caler = () => { try { if (Math.abs(vers.currentTime - pos) > 1) vers.currentTime = pos; } catch { /* pas prêt */ } };
    if (vers.readyState >= 1) caler(); else { vers.addEventListener('loadedmetadata', caler, { once: true }); vers.load(); }
    de.pause();
    if (enLecture) vers.play().catch(() => {});                    // tout de suite : Chrome garde la main sur le son
    if (!arriere) { this.secours.removeAttribute('src'); this.secours.load(); }   // plus de double téléchargement
    this.dispatchEvent(new Event(enLecture ? 'play' : 'pause'));
  }
  play() { return this.actif.play(); }
  pause() { this.finirFondu(); this.actif.pause(); }
  get paused() { return this.actif.paused; }
  get currentTime() { return this.actif.currentTime; }
  set currentTime(v) { this.actif.currentTime = v; }
  get duration() { return this.actif.duration; }
  get volume() { return this.principal.volume; }
  set volume(v) { this.principal.volume = v; this.autre.volume = v; this.secours.volume = v; }
}
